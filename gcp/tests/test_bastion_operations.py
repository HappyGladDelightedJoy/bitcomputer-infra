import sys
import base64
import json
import tempfile
import tarfile
from types import SimpleNamespace
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
try:
    import bastion_operations as ops
except ImportError:
    ops = None
from fixtures import config
from test_gitops import artifacts, inputs


class BastionOperationTests(unittest.TestCase):
    def setUp(self):
        self.assertIsNotNone(ops, 'IAP transport wrapper is missing')

    def test_cluster_reuses_existing_tools_in_order(self):
        commands = ops.remote_commands('cluster', 'emr-dr-example')
        self.assertIn('create', commands[0])
        self.assertIn('reconcile-scaling', commands[1])
        self.assertIn('credentials', commands[2])
        self.assertIn('scripts/smoke.py', commands[3])
        self.assertNotIn('aws', str(commands))
        self.assertNotIn('promote', str(commands))

    def test_no_arbitrary_operation_or_project_shell_input(self):
        for op, project in [('delete', 'emr-dr-example'), ('cluster', 'x; curl evil'), ('promote', 'kdt4-4')]:
            with self.assertRaises(ValueError):
                ops.remote_commands(op, project)

    def test_smoke_runs_existing_capacity_then_service_health_without_writes(self):
        commands = ops.remote_commands('smoke', 'emr-dr-example')
        self.assertIn('scripts/wait_sync.py', commands[1])
        self.assertIn('scripts/smoke.py', commands[2])
        self.assertIn('scripts/service_health.py', commands[3])
        self.assertIn('cluster', commands[3])
        self.assertFalse(any(action in command for command in commands for action in ('apply', 'delete', 'promote')))

    def test_transport_uses_iap_and_fixed_digest_paths(self):
        commands = ops.transport_commands(config(), Path('C:/space directory/bundle.tgz'), 'a' * 64, 'cluster')
        self.assertEqual(commands[0][:3], ['gcloud', 'compute', 'scp'])
        self.assertIn('--tunnel-through-iap', commands[0])
        self.assertIn('--tunnel-through-iap', commands[1])
        remote = commands[1][commands[1].index('--command') + 1]
        self.assertIn('sha256sum', remote)
        self.assertNotIn('space directory', remote)
        self.assertNotIn('curl', remote)

    def test_release_with_extra_secret_cannot_be_packaged(self):
        release = artifacts()
        release['credentials'] = {'password': 'do-not-send'}
        with self.assertRaises(ValueError):
            ops.checked_release(release)

    def test_verification_follows_live_handoff_repo_not_a_hardcoded_repo(self):
        outputs = inputs()
        outputs['gitops_handoff']['value']['repository_url'] = 'https://github.com/other-owner/other-repo.git'
        requests = []
        def command(argv):
            requests.append(argv[-1])
            if '/git/ref/' in argv[-1]:
                return json.dumps({'object': {'sha': 'a' * 40}})
            return json.dumps({'type': 'file', 'encoding': 'base64',
                               'content': base64.b64encode(b'appEnabled: false\n').decode()})
        checked = []
        operator = SimpleNamespace(command=command, git_proxy=lambda: checked.append(True), outputs=lambda: outputs)
        ops.verify_gitops(operator, {'envs/gcp-dr/values.yaml': {'appEnabled': False}}, 'a' * 40, outputs)
        self.assertEqual(checked, [True])
        self.assertTrue(all('/other-owner/other-repo/' in request for request in requests))

    def test_tar_does_not_include_local_state_tfvars_or_arbitrary_handoff_files(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            root = base / 'repo'
            scripts = root / 'gcp/scripts'
            scripts.mkdir(parents=True)
            (scripts / 'cluster.py').write_text('print("ok")')
            handoff = base / 'handoff'
            handoff.mkdir()
            for name in ('cluster-dr.yaml', 'outputs.json'):
                (handoff / name).write_text('{}')
            (handoff / 'terraform.tfstate').write_text('do-not-send')
            (handoff / 'private.tfvars').write_text('do-not-send')
            archive, digest = ops.pack(root, handoff, 'cluster', 'kdt4-4')
            with tarfile.open(archive) as content:
                self.assertEqual(set(content.getnames()), {'cluster-dr.yaml', 'outputs.json', 'scripts/cluster.py', 'run.sh'})
            self.assertEqual(len(digest), 64)


if __name__ == '__main__':
    unittest.main()
