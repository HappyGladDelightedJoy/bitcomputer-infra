"""Adopting the KMS key/alias and AWS Backup vault a teardown kept in AWS but removed from
state. Only the AWS and Terraform process boundaries are fake."""
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import adopt_kept  # noqa: E402
from deploy import CommandFailure, DeploymentError  # noqa: E402

ACCOUNT = '123456789012'
REGION = 'ap-northeast-2'
CLUSTER = 'emr-platform-prod'
NAME_PREFIX = 'emr-platform-prod'
KEY_ID = '1234abcd-12ab-34cd-56ef-1234567890ab'


class FakeCommands:
    def __init__(self):
        self.calls = []
        self.account = ACCOUNT
        self.aliases = [{'AliasName': f'alias/{NAME_PREFIX}-rds', 'TargetKeyId': KEY_ID}]
        self.vaults = [{'BackupVaultName': NAME_PREFIX}]
        self.managed = set()
        self.imported = []

    def __call__(self, argv, cwd=None):
        self.calls.append(list(argv))
        if argv[0] == 'terraform':
            command = argv[2]
            if command == 'state':
                return '\n'.join(sorted(self.managed)) + ('\n' if self.managed else '')
            if command == 'import':
                address, import_id = argv[-2], argv[-1]
                self.managed.add(address)
                self.imported.append((address, import_id))
                return ''
            return ''
        service, operation = argv[1:3]
        if operation == 'get-caller-identity':
            return json.dumps({'Account': self.account})
        if operation == 'list-aliases':
            return json.dumps({'Aliases': self.aliases})
        if operation == 'list-backup-vaults':
            return json.dumps({'BackupVaultList': self.vaults})
        raise AssertionError(f'unexpected call: {argv}')


class AdoptKeptTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        (self.root / 'environments/prod/.terraform').mkdir(parents=True)
        (self.root / 'environments/prod/.terraform/terraform.tfstate').write_text(
            json.dumps({'version': 3, 'backend': {'type': 's3', 'config': {}}}), encoding='utf-8')
        (self.root / 'deployment').mkdir()
        self.config = dict(environment='prod', region=REGION, cluster_name=CLUSTER, project_name='emr-platform',
                           vpc_cidr='10.0.0.0/16',
                           private_app_subnet_cidrs=['10.0.10.0/24', '10.0.11.0/24', '10.0.12.0/24'],
                           private_data_subnet_cidrs=['10.0.20.0/24', '10.0.21.0/24', '10.0.22.0/24'])
        (self.root / 'deployment/prod.json').write_text(json.dumps(self.config), encoding='utf-8')
        self.fake = FakeCommands()
        self.inputs = adopt_kept.AdoptKept(self.root, command=self.fake, now=lambda: 1000, out=io.StringIO())

    def test_imports_every_kept_resource_missing_from_state(self):
        pending = self.inputs.adopt('prod')
        self.assertEqual(pending, [
            ('module.security.aws_kms_key.rds', KEY_ID),
            ('module.security.aws_kms_alias.rds', f'alias/{NAME_PREFIX}-rds'),
            ('module.data.aws_backup_vault.main', NAME_PREFIX),
        ])
        self.assertEqual(self.fake.imported, pending)

    def test_dry_run_prints_but_imports_nothing(self):
        pending = self.inputs.adopt('prod', dry_run=True)
        self.assertEqual(len(pending), 3)
        self.assertEqual(self.fake.imported, [])
        self.assertFalse(any(call[0] == 'terraform' and call[2] == 'import' for call in self.fake.calls))

    def test_a_resource_already_in_state_is_left_alone(self):
        self.fake.managed = {'module.security.aws_kms_key.rds'}
        pending = self.inputs.adopt('prod')
        self.assertNotIn('module.security.aws_kms_key.rds', [address for address, _ in pending])
        self.assertEqual(len(pending), 2)

    def test_nothing_pending_when_state_already_matches_aws(self):
        self.fake.managed = {'module.security.aws_kms_key.rds', 'module.security.aws_kms_alias.rds',
                             'module.data.aws_backup_vault.main'}
        pending = self.inputs.adopt('prod')
        self.assertEqual(pending, [])
        self.assertEqual(self.fake.imported, [])

    def test_a_resource_absent_from_aws_is_skipped_not_imported(self):
        # A genuinely empty account (first-ever build): nothing was ever kept.
        self.fake.aliases = []
        self.fake.vaults = []
        pending = self.inputs.adopt('prod')
        self.assertEqual(pending, [])

    def test_the_kms_alias_lookup_is_scoped_to_this_environment(self):
        self.fake.aliases = [{'AliasName': 'alias/emr-platform-dev-rds', 'TargetKeyId': 'other-key'}]
        pending = self.inputs.adopt('prod')
        self.assertNotIn('module.security.aws_kms_key.rds', [address for address, _ in pending])
        self.assertNotIn('module.security.aws_kms_alias.rds', [address for address, _ in pending])

    def test_expired_credentials_are_refused_before_any_lookup(self):
        def failing(argv, cwd=None):
            if argv[0] == 'aws' and argv[2] == 'get-caller-identity':
                raise CommandFailure('aws', 255, stderr='session expired')
            return self.fake(argv, cwd)
        self.inputs = adopt_kept.AdoptKept(self.root, command=failing, now=lambda: 1000, out=io.StringIO())
        with self.assertRaises(DeploymentError) as caught:
            self.inputs.adopt('prod')
        self.assertIn('aws login', str(caught.exception))
        self.assertFalse(self.fake.imported)


if __name__ == '__main__':
    unittest.main()
