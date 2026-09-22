from argparse import Namespace
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from common import CommandError, ConfigError
from file_backup import MANAGER, backup_path, commands, create, retention, source_path


def options(**changes):
    value = dict(project='unit-test-project', instance='dr-files', location='asia-northeast3-a',
                 file_share='files', backup_region='asia-northeast3', backup_name='daily-20260921',
                 execute=False, confirm_source=None, keep_days=30, keep_count=1)
    value.update(changes)
    return Namespace(**value)


def backup(args=None, suffix=None, created='2026-09-21T00:00:00Z', **changes):
    args = args or options()
    value = dict(name=backup_path(args) if suffix is None else backup_path(args).rsplit('/', 1)[0] + '/' + suffix,
                 sourceInstance=source_path(args), sourceFileShare=args.file_share, state='READY',
                 createTime=created, labels={'managed-by': MANAGER})
    value.update(changes)
    return value


NOW = datetime(2026, 9, 21, 1, tzinfo=timezone.utc)


class FileBackupTests(unittest.TestCase):
    def test_default_dry_run_does_not_invoke_cloud(self):
        runner = Mock(side_effect=AssertionError('must not call cloud'))
        result = create(options(), runner)
        self.assertEqual(result['cloud_calls'], 0)
        runner.assert_not_called()
        self.assertNotIn('--async', result['commands']['create'])

    def test_basic_and_regional_source_location_flags(self):
        self.assertIn('--instance-zone=asia-northeast3-a', commands(options())['create'])
        self.assertIn('--instance-location=asia-northeast3', commands(options(location='asia-northeast3'))['create'])

    def test_execute_requires_exact_source_before_any_cloud_call(self):
        runner = Mock()
        with self.assertRaises(ConfigError):
            create(options(execute=True, confirm_source='dr-files'), runner)
        runner.assert_not_called()

    def execute_args(self):
        args = options(execute=True)
        args.confirm_source = source_path(args)
        return args

    def source(self, args):
        return dict(name=source_path(args), state='READY', fileShares=[{'name': args.file_share}])

    def test_execute_checks_source_inventory_and_success(self):
        args = self.execute_args()
        runner = Mock(side_effect=[self.source(args), [], {}, backup(args)])
        result = create(args, runner)
        self.assertEqual(result['state'], 'READY')
        self.assertEqual(runner.call_count, 4)
        self.assertEqual([call.args[0] for call in runner.call_args_list], list(commands(args).values()))

    def test_wrong_source_share_and_state_stop_before_create(self):
        args = self.execute_args()
        for update in ({'name': 'projects/other/locations/x/instances/y'}, {'fileShares': []}, {'state': 'REPAIRING'}):
            value = self.source(args) | update
            runner = Mock(side_effect=[value])
            with self.subTest(update=update), self.assertRaises(ConfigError):
                create(args, runner)
            self.assertEqual(runner.call_count, 1)

    def test_existing_name_and_in_progress_backup_stop_before_create(self):
        args = self.execute_args()
        for value in (backup(args), backup(args, suffix='other', state='CREATING')):
            runner = Mock(side_effect=[self.source(args), [value]])
            with self.subTest(value=value), self.assertRaises(ConfigError):
                create(args, runner)
            self.assertEqual(runner.call_count, 2)

    def test_command_failure_does_not_report_success(self):
        args = self.execute_args()
        runner = Mock(side_effect=[self.source(args), [], CommandError('timeout')])
        with self.assertRaises(CommandError):
            create(args, runner)
        self.assertEqual(runner.call_count, 3)

    def test_final_state_and_exact_source_required(self):
        args = self.execute_args()
        for change in ({'state': 'FINALIZING'}, {'sourceFileShare': 'other'}, {'sourceInstance': 'wrong'}, {'name': 'wrong'}, {'labels': {}}):
            runner = Mock(side_effect=[self.source(args), [], {}, backup(args, **change)])
            with self.subTest(change=change), self.assertRaises(ConfigError):
                create(args, runner)

    def test_retention_ignores_foreign_and_unowned_backups(self):
        values = [backup(), backup(suffix='old', created='2026-07-01T00:00:00Z')]
        for change in ({'sourceInstance': 'other'}, {'sourceFileShare': 'other'}, {'labels': {}},
                       {'name': 'projects/other-project/locations/asia-northeast3/backups/old'}):
            values.append(backup(suffix='foreign', created='2026-07-01T00:00:00Z', **change))
        result = retention(values, options(), NOW)
        self.assertEqual(result['candidates_for_manual_review'], [backup(suffix='old')['name']])
        self.assertEqual(len(result['ignored']), 4)
        self.assertFalse(result['delete_executed'])

    def test_retention_protects_minimum_count_and_requires_recent_copy(self):
        values = [backup(suffix='old', created='2026-07-01T00:00:00Z')]
        self.assertEqual(retention(values, options(), NOW)['candidates_for_manual_review'], [])
        values.append(backup())
        self.assertEqual(retention(values, options(keep_count=2), NOW)['candidates_for_manual_review'], [])

    def test_retention_rejects_bad_time_nonready_and_duplicate_identity(self):
        for change in ({'createTime': 'bad'}, {'createTime': '2026-09-22T00:00:00Z'}, {'state': 'DELETING'}):
            with self.subTest(change=change), self.assertRaises(ConfigError):
                retention([backup(**change)], options(), NOW)
        with self.assertRaises(ConfigError):
            retention([backup(), deepcopy(backup())], options(), NOW)


if __name__ == '__main__':
    unittest.main()
