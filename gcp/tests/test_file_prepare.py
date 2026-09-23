import sys
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from fixtures import config
import bastion_operations as ops
try:
    import file_prepare
except ImportError:
    file_prepare = None


class FilePreparationTests(unittest.TestCase):
    def setUp(self):
        self.assertIsNotNone(file_prepare, 'Bastion file preparation helper is missing')

    def test_files_operation_uses_bastion_without_kubernetes_job(self):
        commands = ops.remote_commands('files', 'emr-dr-example')
        self.assertEqual(len(commands), 1)
        self.assertIn('scripts/file_prepare.py', commands[0])
        self.assertNotIn('kubectl', str(commands))
        self.assertNotIn('aws', str(commands))

    def test_only_two_directories_and_uid_write_probe_then_unmount(self):
        calls = []
        file_prepare.prepare(config(), runner=lambda cmd: calls.append(cmd))
        mount = calls[0]
        self.assertEqual(mount[:3], ['sudo', '-n', '/sbin/mount.nfs'])
        self.assertIn('10.90.2.2:/emr', mount)
        root = mount[-1]
        directories = [cmd[-1] for cmd in calls if 'mkdir' in cmd]
        self.assertEqual(directories, [str(Path(root) / name) for name in ('certificates', 'images')])
        probes = [cmd for cmd in calls if 'setpriv' in cmd]
        self.assertEqual(len(probes), 2)
        self.assertTrue(all('--reuid=1000' in cmd and '--regid=1000' in cmd for cmd in probes))
        self.assertEqual(calls[-1], ['sudo', '-n', 'umount', root])
        self.assertFalse(Path(root).exists())
        self.assertNotIn('-R', str(calls))

    def test_failed_directory_operation_stops_and_unmounts(self):
        calls = []
        def run(cmd):
            calls.append(cmd)
            if 'chown' in cmd:
                raise subprocess.CalledProcessError(1, cmd)
        with self.assertRaises(subprocess.CalledProcessError):
            file_prepare.prepare(config(), runner=run)
        self.assertEqual(calls[-1][2], 'umount')
        self.assertFalse(any('setpriv' in cmd for cmd in calls))

    def test_symlink_check_failure_stops_before_mkdir(self):
        calls = []
        def run(cmd):
            calls.append(cmd)
            if 'test' in cmd:
                raise subprocess.CalledProcessError(1, cmd)
        with self.assertRaises(subprocess.CalledProcessError):
            file_prepare.prepare(config(), runner=run)
        self.assertFalse(any('mkdir' in cmd for cmd in calls))
        self.assertEqual(calls[-1][2], 'umount')

    def test_missing_storage_or_invalid_source_never_mounts(self):
        for storage in (None, {'ip_address': '8.8.8.8', 'file_share': 'emr'},
                        {'ip_address': '10.90.2.2', 'file_share': '../bad'}):
            value = config()
            value['infrastructure']['filestore'] = storage
            calls = []
            with self.assertRaises(ValueError):
                file_prepare.prepare(value, runner=lambda cmd: calls.append(cmd))
            self.assertEqual(calls, [])


if __name__ == '__main__':
    unittest.main()