import sys
import unittest
from pathlib import Path
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from common import ConfigError
from gitops_bootstrap import install_plan, refresh_credentials, check_resume_state
from service import check_gitops_owner


class BootstrapTests(unittest.TestCase):
    def test_eso_before_argo_and_credentials_before_root(self):
        from test_gitops import inputs, artifacts
        from fixtures import config
        commands = install_plan(inputs(), artifacts(), config(), 'bundle', 'kubeconfig')
        self.assertIn('external-secrets', commands[0])
        self.assertTrue(any('/emr-charts/external-secrets' in x for x in commands[0]))
        self.assertIn('--version=2.10.0', commands[0])
        argo = next(c for c in commands if 'argocd' in c and c[0] == 'helm')
        self.assertIn('--version=10.9.2', argo)
        self.assertTrue(all('--kubeconfig=kubeconfig' in c for c in commands))
        self.assertNotIn('root-app.yaml', str(commands))

    def test_refresh_does_not_accept_expired_secret_or_print_token(self):
        cloud = Mock(side_effect=[None, None, {'metadata': {'annotations': {'emr.io/token-expiry': '1100'}}},
                                 {'metadata': {'annotations': {'emr.io/token-expiry': '1100'}}}])
        with self.assertRaises(ConfigError):
            refresh_credentials(['kubectl'], cloud=cloud, now=1000, attempts=1)
        for call in cloud.call_args_list:
            text = str(call)
            self.assertNotIn('data.password', text)
            self.assertNotIn('base64', text)

    def test_helm_cannot_overwrite_argocd_owned_resources(self):
        check_gitops_owner({'items': []}, 'bitcomputer')
        with self.assertRaises(ConfigError):
            check_gitops_owner({'items': [{'metadata': {'namespace': 'bitcomputer'}, 'data': {'owner': 'argocd'}}]}, 'bitcomputer')

    def test_resume_refuses_a_different_repository_revision_or_path(self):
        from test_gitops import inputs
        expected = {'repoURL': inputs()['gitops_handoff']['value']['proxy_url'], 'targetRevision': 'main', 'path': 'gcp/argocd'}
        check_resume_state({'spec': {'source': expected}}, expected)
        for key, val in [('repoURL', 'https://github.com/untrusted'), ('targetRevision', 'other'), ('path', 'argocd')]:
            with self.assertRaises(ConfigError):
                check_resume_state({'spec': {'source': dict(expected, **{key: val})}}, expected)


if __name__ == '__main__':
    unittest.main()
