import copy
import json
from pathlib import Path
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import preparation as prep
from test_gitops import artifacts


class PreparationTests(unittest.TestCase):
    def certificate(self):
        return {'domain': 'www.example.com', 'name': 'emr-dr-https', 'dns_authorization': [
            {'name': '_acme-challenge.www.example.com.', 'type': 'CNAME', 'data': 'token.authorize.certificatemanager.goog.'}]}

    def test_certificate_create_is_scoped_and_does_not_touch_traffic(self):
        batch = prep.certificate_change(self.certificate(), 'example.com.', [])
        self.assertEqual(batch['Changes'][0]['Action'], 'CREATE')
        self.assertTrue(batch['Changes'][0]['ResourceRecordSet']['Name'].startswith('_acme-challenge.'))
        existing = [batch['Changes'][0]['ResourceRecordSet']]
        self.assertIsNone(prep.certificate_change(self.certificate(), 'example.com.', existing))
        existing[0]['ResourceRecords'][0]['Value'] = 'another-target.'
        with self.assertRaises(ValueError):
            prep.certificate_change(self.certificate(), 'example.com.', existing)

    def test_certificate_rejects_wrong_zone_and_service_record(self):
        for zone, name in [('other.com.', '_acme-challenge.www.example.com.'), ('example.com.', 'www.example.com.')]:
            cert = self.certificate()
            cert['dns_authorization'][0]['name'] = name
            with self.assertRaises(ValueError):
                prep.certificate_change(cert, zone, [])

    def test_release_checks_all_nine_artifacts_and_image_digests(self):
        refs = prep.release_refs(artifacts(), {'charts': 'asia-northeast3-docker.pkg.dev/emr-dr-example/emr-charts'})
        self.assertEqual(len(refs), 9)
        self.assertEqual(sum('@sha256:' in ref for ref in refs), 6)
        image = refs[0]
        prep.check_artifact(image, {'image_summary': {'digest': image.split('@')[1]}})
        with self.assertRaises(ValueError):
            prep.check_artifact(image, {'image_summary': {'digest': 'sha256:' + '0' * 64}})

    def test_redis_merge_preserves_app_secrets_and_requires_live_tls(self):
        current = {'MYSQL_USER': 'app', 'MYSQL_PASSWORD': 'keep', 'JWT_SECRET': 'keep-jwt', 'EXTRA': 'keep-too'}
        live = {'state': 'READY', 'authEnabled': True, 'transitEncryptionMode': 'SERVER_AUTHENTICATION',
                'serverCaCerts': [{'cert': 'PEM', 'expireTime': '2099-01-01T00:00:00Z'}]}
        with patch('preparation.valid_ca', return_value=True):
            merged = prep.redis_secret(current, live, 'new-auth')
        self.assertEqual({k: merged[k] for k in current}, current)
        self.assertEqual(merged['SPRING_DATA_REDIS_PASSWORD'], 'new-auth')
        self.assertEqual(current.get('REDIS_CA_PEM'), None)
        for field, value in [('authEnabled', False), ('state', 'CREATING'), ('serverCaCerts', [])]:
            bad = copy.deepcopy(live)
            bad[field] = value
            with patch('preparation.valid_ca', return_value=True), self.assertRaises(ValueError):
                prep.redis_secret(current, bad, 'new-auth')

    def test_secret_command_failure_never_leaks_stderr_or_payload(self):
        from types import SimpleNamespace
        with patch('preparation.shutil.which', return_value='gcloud'), patch('preparation.subprocess.run',
                return_value=SimpleNamespace(returncode=1, stdout='SECRET', stderr='SECRET')):
            with self.assertRaises(ValueError) as error:
                prep.sensitive_command(['gcloud', 'secrets'], 'SECRET')
        self.assertNotIn('SECRET', str(error.exception))

    def test_certificate_flow_uses_create_only_and_waiter_with_empty_response(self):
        calls = []
        cert = self.certificate()
        def command(args):
            calls.append(args)
            if 'get-caller-identity' in args:
                return json.dumps({'Account': '123456789012'})
            if 'get-hosted-zone' in args:
                return json.dumps({'HostedZone': {'Name': 'example.com.', 'Config': {'PrivateZone': False}}})
            if 'list-resource-record-sets' in args:
                return json.dumps({'ResourceRecordSets': []})
            if 'change-resource-record-sets' in args:
                batch = json.loads(args[args.index('--change-batch') + 1])
                self.assertEqual(batch['Changes'][0]['Action'], 'CREATE')
                return json.dumps({'ChangeInfo': {'Id': '/change/C1'}})
            if 'wait' in args:
                return ''
            self.fail(str(args))
        op = SimpleNamespace(outputs=lambda: {'certificate_handoff': {'value': cert}}, command=command,
               cloud=lambda *args: {'managed': {'domains': [cert['domain']], 'state': 'ACTIVE'}},
               profile={'aws_source': {'account_id': '123456789012'}})
        prep.prepare_certificate(op, 'Z12345', 'operator', False)
        self.assertFalse(any('change-resource-record-sets' in c for c in calls))
        prep.prepare_certificate(op, 'Z12345', 'operator', True)
        self.assertEqual(sum('change-resource-record-sets' in c for c in calls), 1)
        op.profile['aws_source']['account_id'] = '000000000000'
        calls.clear()
        with self.assertRaises(ValueError):
            prep.prepare_certificate(op, 'Z12345', 'operator', True)
        self.assertEqual(len(calls), 1)

    def secret_fixture(self):
        from fixtures import HANDOFF
        current = {'MYSQL_USER': 'app', 'MYSQL_PASSWORD': 'DO_NOT_PRINT', 'JWT_SECRET': 'KEEP', 'EXTRA': 'PRESERVE'}
        versions = {'1': current}
        calls = []
        live = {'state': 'READY', 'authEnabled': True, 'transitEncryptionMode': 'SERVER_AUTHENTICATION',
                'host': HANDOFF['redis']['host'], 'port': HANDOFF['redis']['port'],
                'authorizedNetwork': HANDOFF['network'], 'serverCaCerts': [{'cert': 'CA'}]}
        def command(args, payload):
            calls.append((args, payload))
            if args[1:4] == ['secrets', 'versions', 'describe']:
                return json.dumps({'name': 'projects/x/secrets/s/versions/' + str(len(versions)), 'state': 'ENABLED'})
            if args[1:4] == ['secrets', 'versions', 'access']:
                return json.dumps(versions[args[4]])
            if args[1:4] == ['secrets', 'versions', 'add']:
                number = str(len(versions) + 1)
                versions[number] = json.loads(payload)
                return json.dumps({'name': 'projects/x/secrets/s/versions/' + number})
            if args[1:4] == ['redis', 'instances', 'describe']:
                return json.dumps(live)
            if args[1:4] == ['redis', 'instances', 'get-auth-string']:
                return json.dumps({'authString': 'AUTH_SECRET'})
            self.fail(str(args))
        op = SimpleNamespace(project=HANDOFF['project_id'], region=HANDOFF['region'], name='emr-platform-dr',
                             outputs=lambda: {'handoff': {'value': HANDOFF}})
        return op, command, versions, calls

    def test_secret_sync_rechecks_version_preserves_fields_and_is_idempotent(self):
        op, command, versions, calls = self.secret_fixture()
        with patch('preparation.valid_ca', return_value=True):
            prep.sync_redis_secret(op, False, command)
            self.assertEqual(len(versions), 1)
            prep.sync_redis_secret(op, True, command)
            prep.sync_redis_secret(op, True, command)
        self.assertEqual(len(versions), 2)
        for key, value in versions['1'].items():
            self.assertEqual(versions['2'][key], value)
        self.assertEqual(sum(args[1:4] == ['secrets', 'versions', 'add'] for args, _ in calls), 1)
        self.assertFalse(any('AUTH_SECRET' in str(args) for args, _ in calls))

    def test_concurrent_secret_update_stops_before_write(self):
        op, command, versions, calls = self.secret_fixture()
        count = 0
        def concurrent(args, payload):
            nonlocal count
            if args[1:4] == ['secrets', 'versions', 'describe']:
                count += 1
                if count == 2:
                    versions['2'] = dict(versions['1'], JWT_SECRET='new')
            return command(args, payload)
        with patch('preparation.valid_ca', return_value=True), self.assertRaises(ValueError):
            prep.sync_redis_secret(op, True, concurrent)
        self.assertFalse(any(args[1:4] == ['secrets', 'versions', 'add'] for args, _ in calls))

    def test_expired_and_invalid_ca_are_rejected(self):
        self.assertFalse(prep.valid_ca({'cert': 'bad', 'expireTime': '2099-01-01T00:00:00Z'}))
        self.assertFalse(prep.valid_ca({'cert': 'bad', 'expireTime': '2000-01-01T00:00:00Z'}))

    def test_live_release_checks_fail_on_missing_artifact_and_mutable_chart_repo(self):
        from fixtures import HANDOFF
        calls = []
        release = artifacts()
        def cloud(*args):
            calls.append(args)
            if args[:3] == ('artifacts', 'docker', 'images'):
                ref = args[4]
                return {'image_summary': {'digest': ref.split('@')[1] if '@' in ref else 'sha256:' + 'a' * 64}}
            if args[:2] == ('artifacts', 'repositories'):
                return {'dockerConfig': {'immutableTags': True}}
            if args[:2] == ('container', 'get-server-config'):
                return {'validMasterVersions': [release['gke_version']], 'validNodeVersions': [release['gke_version']]}
            if args[:2] == ('compute', 'images'):
                return {'status': 'READY'}
            self.fail(str(args))
        op = SimpleNamespace(project=HANDOFF['project_id'], region=HANDOFF['region'], cloud=cloud,
              outputs=lambda: {'handoff': {'value': HANDOFF}}, profile={
              'repository_names': {'charts': 'emr-charts'}, 'dynamic': {
              'gke_version': release['gke_version'], 'bastion_image': f"projects/{HANDOFF['project_id']}/global/images/bastion-v1"}})
        prep.verify_release(op, release)
        self.assertEqual(len([c for c in calls if c[:3] == ('artifacts', 'docker', 'images')]), 9)
        op.cloud = lambda *args: {} if args[:2] == ('artifacts', 'repositories') else cloud(*args)
        with self.assertRaises(ValueError):
            prep.verify_release(op, release)
        op.cloud = lambda *args: {}
        with self.assertRaises(ValueError):
            prep.verify_release(op, release)


if __name__ == '__main__':
    unittest.main()
