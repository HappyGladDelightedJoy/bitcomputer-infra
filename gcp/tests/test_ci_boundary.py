from pathlib import Path
import subprocess
import unittest
import yaml


class CiBoundaryTests(unittest.TestCase):
    def test_gcp_dr_has_no_custom_observability_stack(self):
        root = Path(__file__).resolve().parents[2]
        gcp = root / 'gcp'
        self.assertFalse((gcp / 'modules/60-observability').exists())
        terraform = '\n'.join(
            path.read_text(encoding='utf-8')
            for path in (gcp / 'environments/dr').glob('*.tf')
        )
        for forbidden in (
            'module "observability"',
            'google_monitoring_alert_policy',
            'notification_channels',
            'sql_replica_lag_threshold_seconds',
        ):
            self.assertNotIn(forbidden, terraform)

    def test_gcp_validation_has_no_write_token_or_cloud_credentials(self):
        root = Path(__file__).resolve().parents[2]
        workflow = yaml.load((root / '.github/workflows/gcp-validate.yml').read_text(encoding='utf-8'), Loader=yaml.BaseLoader)
        self.assertEqual(workflow['permissions'], {'contents': 'read'})
        self.assertIn('pull_request', workflow['on'])
        self.assertNotIn('paths', workflow['on']['pull_request'])
        steps = workflow['jobs']['validate']['steps']
        self.assertTrue(any(step.get('run') == 'python gcp/scripts/validate.py --init' for step in steps))
        text = str(steps)
        for forbidden in ('secrets.', 'google-github-actions/auth', 'terraform apply', 'id-token', 'pull_request_target'):
            self.assertNotIn(forbidden, text)

    def test_validation_reconfigures_stale_backend_metadata(self):
        root = Path(__file__).resolve().parents[2]
        validator = (root / 'gcp/scripts/validate.py').read_text(encoding='utf-8')
        self.assertIn('"init", "-reconfigure", "-backend=false"', validator)
        self.assertIn('TF_DATA_DIR', validator)

    def test_account_specific_operation_files_are_git_ignored(self):
        root = Path(__file__).resolve().parents[2]
        paths = (
            'gcp/00-bootstrap/backend.hcl',
            'gcp/environments/dr/backend.hcl',
            'gcp/image-build/build.pkrvars.hcl',
            'gcp/deployment/release.json',
            'gcp/deployment/mirror.json',
            'gcp/deployment/failover-evidence.json',
            'gcp/deployment/failback-evidence.json',
            'gcp/deployment/replication-input.json',
        )
        completed = subprocess.run(
            ['git', '-c', f'safe.directory={root}', 'check-ignore', '--no-index', *paths],
            cwd=root,
            text=True,
            encoding='utf-8',
            errors='replace',
            capture_output=True,
            check=False,
        )
        ignored = set(completed.stdout.splitlines())
        self.assertEqual(ignored, set(paths), completed.stderr)
