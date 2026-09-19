#!/usr/bin/env python3
"""Re-adopt the KMS key/alias and AWS Backup vault a teardown kept in AWS.

Teardown `terraform state rm`s module.security.aws_kms_key.rds (+
aws_kms_alias.rds) and module.data.aws_backup_vault.main instead of deleting
them: every RDS snapshot stays encrypted with that key, and the vault holds
recovery points a rebuild must not orphan. The next foundation apply would
try to create them again and fail with AlreadyExists unless they are back in
state first. Run this once, right after 00-backend.tf is in place and before
the first foundation apply of a rebuild.

    python scripts/adopt_kept.py --environment prod --dry-run
    python scripts/adopt_kept.py --environment prod

Only imports a resource that AWS reports by name/alias and Terraform state
does not already manage; a resource already in state, or genuinely absent
from AWS (an empty account, first-ever build), is left alone. Requires the
same S3 backend and AWS credentials as scripts/local_inputs.py, and a
`terraform init` already done in environments/<env>.
"""
import argparse
import sys

if __package__:
    from .deploy import CommandFailure, DeploymentError
    from .local_inputs import LocalInputs
else:
    from deploy import CommandFailure, DeploymentError
    from local_inputs import LocalInputs

# (terraform address, key into the lookup dict built in plan())
IMPORTS = (
    'module.security.aws_kms_key.rds',
    'module.security.aws_kms_alias.rds',
    'module.data.aws_backup_vault.main',
)


class AdoptKept(LocalInputs):
    def kms_key_and_alias(self, name_prefix):
        """(key_id, alias_name) for the kept RDS key, or (None, None) if AWS has neither."""
        alias_name = f'alias/{name_prefix}-rds'
        aliases = self.aws('kms', 'list-aliases').get('Aliases', [])
        for alias in aliases:
            if alias.get('AliasName') == alias_name:
                return alias.get('TargetKeyId'), alias_name
        return None, None

    def backup_vault_name(self, name_prefix):
        vaults = self.aws('backup', 'list-backup-vaults').get('BackupVaultList', [])
        return next((v['BackupVaultName'] for v in vaults if v.get('BackupVaultName') == name_prefix), None)

    def plan(self, environment):
        """(address, import_id) pairs AWS has but state does not, in IMPORTS order."""
        self.load(environment)
        name_prefix = f"{self.config.get('project_name', 'emr-platform')}-{environment}"
        managed = {line.strip() for line in self.tf('state', 'list', '-no-color').splitlines() if line.strip()}
        key_id, alias_name = self.kms_key_and_alias(name_prefix)
        vault_name = self.backup_vault_name(name_prefix)
        found = {
            'module.security.aws_kms_key.rds': key_id,
            'module.security.aws_kms_alias.rds': alias_name,
            'module.data.aws_backup_vault.main': vault_name,
        }
        pending = []
        for address in IMPORTS:
            import_id = found[address]
            if import_id is None:
                self.say(f'{address}: not found in AWS by name, skipped (nothing to adopt)')
            elif address in managed:
                self.say(f'{address}: already in state, skipped')
            else:
                pending.append((address, import_id))
        return pending

    def adopt(self, environment, dry_run=False):
        pending = self.plan(environment)
        if not pending:
            self.say('nothing to import; state already matches AWS')
            return pending
        for address, import_id in pending:
            if dry_run:
                self.say(f'DRY RUN: terraform import {address} {import_id}')
                continue
            self.tf('import', '-input=false', address, import_id)
            self.say(f'imported {address} <- {import_id}')
        return pending


def main(argv=None, inputs=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--environment', required=True, choices=('dev', 'prod'))
    parser.add_argument('--dry-run', action='store_true',
                        help='Print the imports that would run without changing state')
    args = parser.parse_args(argv)
    inputs = inputs or AdoptKept()
    try:
        inputs.adopt(args.environment, dry_run=args.dry_run)
    except CommandFailure as exc:
        print(f'{exc}. See the diagnostics file above.', file=sys.stderr)
        return 1
    except (DeploymentError, ValueError) as exc:
        print(f'Adopting kept resources failed: {exc}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
