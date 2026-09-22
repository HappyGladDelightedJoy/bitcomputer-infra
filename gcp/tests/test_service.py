import copy
import sys
from pathlib import Path
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from common import ConfigError
from service import build_values, check_writable_primary, deployment_commands, check_prepare_allowed, export_inputs
from fixtures import HANDOFF
from fixtures import config as cluster_config
from service import main


def fixture():
    handoff = copy.deepcopy(HANDOFF)
    handoff['sql']['role'] = 'primary'
    return {'handoff': {'value': handoff}, 'service_handoff': {'value': {
        'domain': 'emr.example.com', 'address_name': 'emr-dr-https',
        'certificate_map': 'emr-dr-https', 'security_policy': 'emr-dr-edge',
        'app_service_account': 'emr-dr-app@emr-dr-example.iam.gserviceaccount.com',
        'app_ksa': 'bitcomputer/bitcomputer',
        'eso_ksa': 'external-secrets/external-secrets',
        'filestore_instance': 'emr-dr-files', 'filestore_zone': 'asia-northeast3-a',
        'filestore_capacity_gb': 1024, 'redis_tls_enabled': True,
        'workload_identity_enabled': True,
    }}}


def release():
    registry = HANDOFF['artifact_registry']
    return {'version': '0.3.0', 'app_revision': 'a' * 40,
            'redis_tls_compatible': True,
            'images': {'frontend': registry['images'] + '/frontend@sha256:' + 'a' * 64,
                       'springBoot': registry['images'] + '/spring-boot@sha256:' + 'b' * 64,
                       'sqlProxy': registry['mirror'] + '/cloud-sql-proxy@sha256:' + 'c' * 64}}


class ServiceTests(unittest.TestCase):
    def test_regional_location_survives_export_and_render(self):
        raw = fixture()
        raw['service_handoff']['value']['filestore_location'] = 'asia-northeast3'
        exported = export_inputs(raw)
        self.assertEqual(exported['service_handoff']['value'].get('filestore_location'), 'asia-northeast3')
        values = build_values(exported, release())
        self.assertEqual(values['filestore'].get('location'), 'asia-northeast3')
        self.assertEqual(values['autoscaling'], {'enabled': True, 'minReplicas': 2, 'maxReplicas': 6,
                                               'targetCPUUtilizationPercentage': 70})
        raw['service_handoff']['value'].pop('filestore_zone')
        self.assertEqual(build_values(export_inputs(raw), release())['filestore']['location'], 'asia-northeast3')

    def test_legacy_zone_remains_supported_and_wrong_locations_fail(self):
        self.assertEqual(build_values(export_inputs(fixture()), release())['filestore'].get('location'), 'asia-northeast3-a')
        for location in ('us-central1', 'us-central1-a', '', None, 123, 'asia-northeast3-a/other'):
            raw = fixture()
            raw['service_handoff']['value']['filestore_location'] = location
            with self.subTest(location=location), self.assertRaises(ConfigError):
                build_values(raw, release())

    def test_namespace_mismatch_stops_before_any_deployment_command(self):
        config = cluster_config()
        config['kubernetes']['namespace'] = 'another-namespace'
        arguments = ['service.py', 'prepare', '--terraform-output', 'output.json',
                     '--release', 'release.json', '--values-output', 'values.json',
                     '--config', 'config.json', '--kubeconfig', 'isolated-config']
        with patch('sys.argv', arguments), patch('service.read_json', side_effect=[fixture(), release()]), patch('service.read_config', return_value=config), \
                patch('service.run_json') as run, patch('service.write_json') as write:
            self.assertEqual(main(), 1)
            run.assert_not_called()
            write.assert_not_called()

    def test_export_strips_unregistered_outputs_and_nested_secrets(self):
        raw = fixture()
        raw['admin_password'] = {'value': 'never-export'}
        raw['service_handoff']['value']['password'] = 'never-export'
        self.assertNotIn('never-export', str(export_inputs(raw)))

    def test_prepare_cannot_remove_a_live_application_release(self):
        with self.assertRaises(ConfigError):
            check_prepare_allowed({'appEnabled': True})
        check_prepare_allowed({'appEnabled': False})

    def test_values_carry_no_secrets_and_reuse_live_data_endpoints(self):
        raw = fixture()
        raw['handoff']['value']['password'] = 'never-export'
        values = build_values(raw, release())
        self.assertNotIn('never-export', str(values))
        self.assertEqual(values['sql']['connectionName'], HANDOFF['sql']['connection_name'])
        self.assertEqual(values['redis']['host'], HANDOFF['redis']['host'])
        self.assertEqual(values['replicas'], 2)

    def test_missing_data_and_iam_fail_before_commands(self):
        for key in ('sql', 'redis', 'filestore'):
            raw = fixture()
            raw['handoff']['value'][key] = None
            with self.subTest(key=key), self.assertRaises(ConfigError):
                build_values(raw, release())
        raw = fixture()
        raw['service_handoff']['value']['workload_identity_enabled'] = False
        with self.assertRaises(ConfigError):
            build_values(raw, release())

    def test_external_replica_never_becomes_deployable_from_json_only(self):
        raw = fixture()
        raw['handoff']['value']['sql']['role'] = 'external_replica'
        with self.assertRaises(ConfigError):
            build_values(raw, release())
        for live in ({}, {'state': 'RUNNABLE', 'instanceType': 'READ_REPLICA_INSTANCE'},
                     {'state': 'RUNNABLE', 'instanceType': 'CLOUD_SQL_INSTANCE', 'masterInstanceName': 'source'}):
            with self.subTest(live=live), self.assertRaises(ConfigError):
                check_writable_primary(live)
        check_writable_primary({'state': 'RUNNABLE', 'instanceType': 'CLOUD_SQL_INSTANCE'})

    def test_images_must_be_digest_pinned_in_the_same_projects_registry(self):
        for image in ('docker.io/example/image:latest', HANDOFF['artifact_registry']['images'] + '/spring:sha-1234567',
                      'asia-northeast3-docker.pkg.dev/other-project/emr-images/app@sha256:' + 'a' * 64):
            data = release()
            data['images']['springBoot'] = image
            with self.subTest(image=image), self.assertRaises(ConfigError):
                build_values(fixture(), data)

    def test_old_app_and_plaintext_redis_cannot_pass(self):
        data = release()
        data['redis_tls_compatible'] = False
        with self.assertRaises(ConfigError):
            build_values(fixture(), data)
        raw = fixture()
        raw['service_handoff']['value']['redis_tls_enabled'] = False
        with self.assertRaises(ConfigError):
            build_values(raw, release())

    def test_all_commands_pin_context_and_never_promote_or_switch_dns(self):
        values = build_values(fixture(), release())
        commands = deployment_commands(values, 'values.json', 'dr.tgz', 'gke_test', 'isolated-config')
        self.assertEqual(commands[0][0], 'helm')
        self.assertIn('--kube-context=gke_test', commands[0])
        self.assertIn('--kubeconfig=isolated-config', commands[0])
        self.assertNotIn('promote', str(commands))
        self.assertNotIn('route53', str(commands))


if __name__ == '__main__':
    unittest.main()
