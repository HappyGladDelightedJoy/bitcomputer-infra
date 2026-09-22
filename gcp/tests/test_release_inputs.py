import copy
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
try:
    from release_inputs import build_release
except ImportError:
    build_release = None


class ReleaseInputTests(unittest.TestCase):
    def setUp(self):
        self.assertIsNotNone(build_release, 'publisher receipts need a release builder')
        self.registry = 'asia-northeast3-docker.pkg.dev/kdt4-4/'
        self.profile = {'project_id': 'kdt4-4', 'region': 'asia-northeast3',
                        'repository_names': {'images': 'emr-images', 'mirror': 'emr-mirror', 'charts': 'emr-charts'},
                        'dynamic': {'gke_version': '1.35.8-gke.1036000'}}
        self.app = {name: {'image': self.registry + 'emr-images/' + name + '@sha256:' + digest * 64,
                           'source_sha': 'a' * 40, 'result': 'publish'}
                    for name, digest in [('frontend', 'b'), ('spring-boot', 'c')]}
        self.platform = {'images': [{'ref': self.registry + 'emr-mirror/' + name + '@sha256:' + 'd' * 64}
                                   for name in ('argocd', 'argocd-redis', 'external-secrets', 'cloud-sql-proxy')],
                         'charts': [{'ref': self.registry + 'emr-charts/' + name + ':' + version,
                                     'digest': 'sha256:' + 'e' * 64}
                                    for name, version in [('emr-gcp-dr', '0.4.0'), ('argo-cd', '10.9.2'), ('external-secrets', '2.10.0')]]}

    def test_exact_receipts_choose_actual_chart_version(self):
        release = build_release(self.profile, self.app, self.platform)
        self.assertEqual(release['version'], '0.4.0')
        self.assertEqual(release['images']['springBoot'], self.app['spring-boot']['image'])

    def test_cross_project_mixed_sha_missing_and_duplicate_rejected(self):
        cases = []
        app = copy.deepcopy(self.app)
        app['frontend']['source_sha'] = 'f' * 40
        cases.append((app, self.platform))
        app = copy.deepcopy(self.app)
        app['frontend']['image'] = app['frontend']['image'].replace('kdt4-4', 'another-project')
        cases.append((app, self.platform))
        platform = copy.deepcopy(self.platform)
        platform['images'].pop()
        cases.append((self.app, platform))
        platform = copy.deepcopy(self.platform)
        platform['charts'].append(platform['charts'][0])
        cases.append((self.app, platform))
        for app, platform in cases:
            with self.assertRaises(ValueError):
                build_release(self.profile, app, platform)


if __name__ == '__main__':
    unittest.main()
