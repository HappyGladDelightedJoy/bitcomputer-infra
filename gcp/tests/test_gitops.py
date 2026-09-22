import copy
import sys
import unittest
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from common import ConfigError, read_config, write_config
from test_service import fixture, release
from gitops import build_bundle, check_fresh_credentials, check_gke_version
from git_connection import validate_connection


def inputs():
    value = fixture()
    value['gitops_handoff'] = {'value': {
        'project_id': 'emr-dr-example', 'project_number': '269350746777', 'region': 'asia-northeast3',
        'connection': 'emr-platform-dr-github', 'repository': 'bitcomputer-gitops',
        'repository_url': 'https://github.com/HappyGladDelightedJoy/bitcomputer-gitops.git',
        'proxy_url': 'https://asia-northeast3-git.developerconnect.dev/269350746777/emr-platform-dr-github/bitcomputer-gitops',
        'repository_enabled': True, 'workload_identity_enabled': True,
        'service_account': 'emr-platform-dr-gitops@emr-dr-example.iam.gserviceaccount.com',
        'ksa': 'argocd/gitops-reader',
    }}
    return value


def artifacts():
    value = release()
    registry = inputs()['handoff']['value']['artifact_registry']['mirror']
    value['gke_version'] = '1.35.8-gke.1036000'
    value['externalSecrets'] = {'version': '2.10.0', 'image': registry + '/external-secrets@sha256:' + 'd' * 64}
    value['argocd'] = {'chartVersion': '10.9.2', 'version': 'v3.5.3',
                       'image': registry + '/argocd@sha256:' + 'e' * 64,
                       'redisImage': registry + '/argocd-redis@sha256:' + 'f' * 64}
    return value


class GitOpsTests(unittest.TestCase):
    def test_yaml_bundle_round_trip_keeps_eso_templates_and_types(self):
        bundle = build_bundle(inputs(), artifacts())
        self.assertTrue(bundle['envs/gcp-dr/values.yaml']['gateway']['cdn']['enabled'])
        with tempfile.TemporaryDirectory() as directory:
            for path, value in bundle.items():
                target = Path(directory) / path
                write_config(target, value)
                self.assertEqual(read_config(target), value)
                self.assertFalse(target.read_text(encoding='utf-8').lstrip().startswith('{'))

    def test_standby_and_isolated_roots(self):
        bundle = build_bundle(inputs(), artifacts())
        self.assertFalse(bundle['envs/gcp-dr/values.yaml']['appEnabled'])
        self.assertFalse(any(p.startswith(('argocd/', 'bootstrap/', 'envs/prod/')) for p in bundle))
        app = bundle['gcp/argocd/platform-bitcomputer.yaml']['spec']
        self.assertEqual(app['sources'][0]['chart'], 'emr-gcp-dr')
        self.assertEqual(app['sources'][0]['helm']['releaseName'], 'emr-dr')
        self.assertEqual(app['sources'][0]['helm']['valueFiles'], ['$values/envs/gcp-dr/values.yaml'])
        self.assertEqual(app['sources'][1]['repoURL'], inputs()['gitops_handoff']['value']['proxy_url'])
        self.assertEqual(app['sources'][1]['targetRevision'], 'main')
        self.assertTrue(app['syncPolicy']['automated']['selfHeal'])
        self.assertEqual(app['ignoreDifferences'][0]['jsonPointers'], ['/spec/replicas'])

    def test_wi_generator_refreshes_two_repository_secrets_without_static_keys(self):
        docs = build_bundle(inputs(), artifacts())['gcp/bootstrap/repository-access.yaml']['items']
        generator = next(d for d in docs if d['kind'] == 'GCRAccessToken')
        self.assertEqual(generator['spec']['auth']['workloadIdentity']['serviceAccountRef']['name'], 'gitops-reader')
        secrets = [d for d in docs if d['kind'] == 'ExternalSecret']
        self.assertEqual(len(secrets), 2)
        for secret in secrets:
            self.assertEqual(secret['spec']['refreshInterval'], '30m')
            template = secret['spec']['target']['template']
            self.assertEqual(template['metadata']['labels']['argocd.argoproj.io/secret-type'], 'repository')
            self.assertEqual(template['data']['password'], '{{ .password }}')
            self.assertEqual(template['metadata']['annotations']['emr.io/token-expiry'], '{{ .expiry }}')
        self.assertNotIn('private_key', str(docs))

    def test_large_eso_crds_use_server_side_apply(self):
        bundle = build_bundle(inputs(), artifacts())
        self.assertIn('ServerSideApply=true',
                      bundle['gcp/argocd/platform-external-secrets.yaml']['spec']['syncPolicy']['syncOptions'])
        self.assertNotIn('ServerSideApply=true',
                         bundle['gcp/argocd/platform-bitcomputer.yaml']['spec']['syncPolicy']['syncOptions'])

    def test_argocd_stays_private_and_does_not_overwrite_app_selectors(self):
        values = build_bundle(inputs(), artifacts())['platform/gcp/argocd/values.yaml']
        self.assertEqual(values['server']['service']['type'], 'ClusterIP')
        self.assertFalse(values['dex']['enabled'])
        self.assertFalse(values['notifications']['enabled'])
        self.assertFalse(values['applicationSet']['enabled'])
        self.assertEqual(values['configs']['cm']['application.resourceTrackingMethod'], 'annotation')
        self.assertIn('@sha256:', values['global']['image']['tag'])

    def test_unbound_identity_cross_project_or_unmirrored_image_is_rejected(self):
        for field in ('repository_enabled', 'workload_identity_enabled'):
            value = inputs()
            value['gitops_handoff']['value'][field] = False
            with self.subTest(field=field), self.assertRaises(ConfigError):
                build_bundle(value, artifacts())
        value = inputs()
        value['gitops_handoff']['value']['project_id'] = 'another-project'
        with self.assertRaises(ConfigError):
            build_bundle(value, artifacts())
        for key in ('image', 'redisImage'):
            value = artifacts()
            value['argocd'][key] = 'public.example/image:latest'
            with self.assertRaises(ConfigError):
                build_bundle(inputs(), value)

    def test_expired_or_partially_refreshed_auth_never_passes_cold_start(self):
        valid = {'metadata': {'annotations': {'emr.io/token-expiry': '2100'}}}
        check_fresh_credentials([valid, valid], 1000)
        for records in ([], [valid], [valid, {}], [valid, {'metadata': {'annotations': {'emr.io/token-expiry': '1100'}}}]):
            with self.subTest(records=records), self.assertRaises(ConfigError):
                check_fresh_credentials(records, 1000)

    def test_gateway_cdn_checks_real_gke_build(self):
        check_gke_version('1.35.2-gke.1751000')
        check_gke_version('1.35.8-gke.1036000')
        for value in ('1.35.2-gke.1750999', '1.34.9-gke.9999999', '1.35.8', 'latest'):
            with self.subTest(value=value), self.assertRaises(ConfigError):
                check_gke_version(value)

    def test_proxy_readiness_is_not_inferred_from_terraform_plan(self):
        info = inputs()['gitops_handoff']['value']
        conn = {'installationState': {'stage': 'COMPLETE'}, 'gitProxyConfig': {'enabled': True}}
        link = {'gitProxyUri': info['proxy_url'], 'cloneUri': info['repository_url']}
        validate_connection(info, conn, link)
        for changed in ({'installationState': {'stage': 'PENDING_INSTALL_APP'}, 'gitProxyConfig': {'enabled': True}},
                        {'installationState': {'stage': 'COMPLETE'}, 'gitProxyConfig': {'enabled': False}}):
            with self.assertRaises(ConfigError):
                validate_connection(info, changed, link)
        with self.assertRaises(ConfigError):
            validate_connection(info, conn, dict(link, gitProxyUri='https://github.com/elsewhere'))
        stale = dict(info, proxy_url=info['proxy_url'].replace('269350746777', info['project_id']))
        with self.assertRaises(ConfigError):
            validate_connection(stale, conn, link)


if __name__ == '__main__':
    unittest.main()
