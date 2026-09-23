import json
import queue
import threading
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from local_inputs import LocalInputs


class CommandOutputTests(unittest.TestCase):
    def test_bastion_scripts_support_python_311_syntax(self):
        import ast
        scripts = Path(__file__).resolve().parents[1] / 'scripts'
        for script in sorted(scripts.glob('*.py')):
            with self.subTest(script=script.name):
                ast.parse(script.read_text(encoding='utf-8-sig'), filename=str(script), feature_version=(3, 11))

    def test_remote_failure_without_captured_stderr(self):
        import common
        with patch('common.shutil.which', return_value='kubectl'), patch(
                'common.subprocess.run', return_value=subprocess.CompletedProcess([], 1)):
            with self.assertRaisesRegex(common.CommandError, 'kubectl.*1'):
                common.run_json(['kubectl', 'apply', '-f', 'manifest.yaml'], expect_json=False)
    def operator(self, directory):
        op = object.__new__(LocalInputs)
        op.root = Path(directory)
        op.work = Path(directory)
        return op

    def test_apply_inherits_console_and_does_not_capture_output(self):
        with tempfile.TemporaryDirectory() as directory:
            op = self.operator(directory)
            with patch('local_inputs.shutil.which', return_value='terraform.exe'), patch(
                    'local_inputs.subprocess.run', return_value=subprocess.CompletedProcess([], 0)) as run:
                self.assertEqual(op._command(['terraform', '-chdir=example', 'apply', 'plan.tfplan']), '')
            options = run.call_args.kwargs
            self.assertFalse(options.get('capture_output', False))
            self.assertIsNone(options.get('stdout'))
            self.assertIsNone(options.get('stderr'))
            self.assertEqual(options['timeout'], 7200)

    def test_apply_failure_points_to_visible_terminal_error(self):
        with tempfile.TemporaryDirectory() as directory:
            op = self.operator(directory)
            with patch('local_inputs.shutil.which', return_value='terraform.exe'), patch(
                    'local_inputs.subprocess.run', return_value=subprocess.CompletedProcess([], 1)):
                with self.assertRaisesRegex(ValueError, 'terraform apply.*1.*터미널'):
                    op._command(['terraform', '-chdir=example', 'apply', 'plan.tfplan'])
            self.assertEqual(list(Path(directory).glob('failure-*.log')), [])

    def test_json_reads_stay_captured_even_when_a_later_argument_is_apply(self):
        for argv in (['terraform', '-chdir=example', 'output', '-json'],
                     ['terraform', '-chdir=example', 'show', '-json', 'apply'],
                     ['gcloud', 'secrets', 'versions', 'access', 'latest']):
            with self.subTest(argv=argv), tempfile.TemporaryDirectory() as directory:
                op = self.operator(directory)
                with patch('local_inputs.shutil.which', return_value='tool.exe'), patch(
                        'local_inputs.subprocess.run', return_value=subprocess.CompletedProcess([], 0, 'PRIVATE', '')) as run:
                    self.assertEqual(op._command(argv), 'PRIVATE')
                self.assertTrue(run.call_args.kwargs['capture_output'])

    def test_real_process_progress_is_visible_before_completion(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'apply').write_text(
                "import sys\nprint('Creating resource', flush=True)\n"
                "print('Progress on stderr', file=sys.stderr, flush=True)\n"
                "input()\nprint('Creation complete', flush=True)\n", encoding='utf-8')
            scripts = str(Path(__file__).resolve().parents[1] / 'scripts')
            driver = (
                "import sys\nfrom pathlib import Path\nfrom unittest.mock import patch\n"
                f"sys.path.insert(0, {scripts!r})\nfrom local_inputs import LocalInputs\n"
                "op = object.__new__(LocalInputs)\nop.root = Path.cwd()\nop.work = Path.cwd()\n"
                "with patch('local_inputs.shutil.which', return_value=sys.executable):\n"
                "    op._command(['terraform', 'apply'])\n")
            with subprocess.Popen([sys.executable, '-u', '-c', driver], cwd=root,
                                  stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                  stderr=subprocess.STDOUT, text=True, encoding='utf-8') as process:
                first = queue.Queue()
                reader = threading.Thread(target=lambda: first.put([process.stdout.readline(), process.stdout.readline()]), daemon=True)
                reader.start()
                try:
                    self.assertEqual([line.strip() for line in first.get(timeout=10)],
                                     ['Creating resource', 'Progress on stderr'])
                    reader.join(timeout=1)
                    self.assertIsNone(process.poll(), 'progress must be visible while the child is running')
                    rest, _ = process.communicate('continue\n', timeout=10)
                    self.assertEqual(process.returncode, 0)
                    self.assertIn('Creation complete', rest)
                finally:
                    if process.poll() is None:
                        process.kill()
                        process.communicate(timeout=10)

    def test_iap_transfer_and_remote_commands_use_console(self):
        for action in ('scp', 'ssh'):
            with self.subTest(action=action), tempfile.TemporaryDirectory() as directory:
                with patch('local_inputs.shutil.which', return_value='gcloud.cmd'), patch(
                        'local_inputs.subprocess.run', return_value=subprocess.CompletedProcess([], 0)) as run:
                    self.assertEqual(self.operator(directory)._command(['gcloud', 'compute', action, 'bastion']), '')
                self.assertFalse(run.call_args.kwargs.get('capture_output', False))

    def test_remote_gke_progress_does_not_break_json_return(self):
        from common import run_json
        with patch('common.shutil.which', return_value='gcloud'), patch(
                'common.subprocess.run', return_value=subprocess.CompletedProcess([], 0, '{"ok": true}', None)) as run:
            self.assertEqual(run_json(['gcloud', 'container', 'clusters', 'create', 'example']), {'ok': True})
        self.assertEqual(run.call_args.kwargs.get('stdout'), subprocess.PIPE)
        self.assertIsNone(run.call_args.kwargs.get('stderr'))
        self.assertFalse(run.call_args.kwargs.get('capture_output', False))

    def test_remote_apply_output_inherits_console(self):
        from common import run_json
        with patch('common.shutil.which', return_value='kubectl'), patch(
                'common.subprocess.run', return_value=subprocess.CompletedProcess([], 0)) as run:
            self.assertIsNone(run_json(['kubectl', 'apply', '-f', 'root.yaml'], expect_json=False))
        self.assertIsNone(run.call_args.kwargs.get('stdout'))
        self.assertFalse(run.call_args.kwargs.get('capture_output', False))

    def test_internal_failure_keeps_private_diagnostics(self):
        with tempfile.TemporaryDirectory() as directory:
            op = self.operator(directory)
            with patch('local_inputs.shutil.which', return_value='terraform.exe'), patch(
                    'local_inputs.subprocess.run', return_value=subprocess.CompletedProcess([], 1, '', 'PRIVATE')):
                with self.assertRaisesRegex(ValueError, '비공개 진단 파일') as failure:
                    op._command(['terraform', 'output', '-json'])
            self.assertNotIn('PRIVATE', str(failure.exception))
            logs = list(Path(directory).glob('failure-*.log'))
            self.assertEqual(len(logs), 1)
            self.assertEqual(json.loads(logs[0].read_text(encoding='utf-8'))['stderr'], 'PRIVATE')


if __name__ == '__main__':
    unittest.main()
