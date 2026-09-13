"""Offline checks for the first-sync waiter. Only the AWS CLI boundary is fake."""
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import wait_sync  # noqa: E402

CHILDREN = ['bitcomputer', 'platform-aws-load-balancer-controller', 'platform-karpenter']
HINT = 'kubectl get applications failed; is the Argo CD capability installed?'
BASH = 'C:/Program Files/Git/bin/bash.exe' if os.name == 'nt' else shutil.which('bash')


def shell_path(path):
    # Git Bash splits PATH on colons, so C:/x has to be written /c/x there.
    posix = Path(path).resolve().as_posix()
    return f'/{posix[0].lower()}{posix[2:]}' if os.name == 'nt' else posix


def app(name, sync='Synced', health='Healthy', children=(), phase='Succeeded', message='', conditions=()):
    return {'name': name, 'sync': sync, 'health': health, 'phase': phase, 'message': message,
            'conditions': list(conditions), 'children': sorted(children)}


def green():
    return [app('root', children=CHILDREN), *[app(name) for name in CHILDREN]]


class FakeAws:
    def __init__(self, observations, bastions=1, status='Success', stderr=''):
        self.observations = list(observations)
        self.bastions = bastions
        self.status = status
        self.stderr = stderr
        self.calls = []

    def __call__(self, argv):
        self.calls.append(argv)
        operation = argv[2]
        if operation == 'describe-instances':
            instances = [{'InstanceId': f'i-{n}'} for n in range(self.bastions)]
            return json.dumps({'Reservations': [{'Instances': instances}]})
        if operation == 'send-command':
            return json.dumps({'Command': {'CommandId': f'c-{len(self.calls)}'}})
        if operation == 'get-command-invocation':
            current = self.observations.pop(0) if len(self.observations) > 1 else self.observations[0]
            output = current if isinstance(current, str) else f'{wait_sync.READY}\n{json.dumps(current)}\n'
            return json.dumps({'Status': self.status, 'StandardOutputContent': output,
                               'StandardErrorContent': self.stderr})
        raise AssertionError(argv)

    def sent(self):
        return [argv for argv in self.calls if argv[2] == 'send-command']


class Clock:
    def __init__(self):
        self.value = 0.0

    def now(self):
        return self.value

    def sleep(self, seconds):
        self.value += seconds


class Base(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        root = Path(self.temp.name)
        (root / 'deployment').mkdir()
        (root / 'deployment/prod.json').write_text(json.dumps(
            {'environment': 'prod', 'region': 'ap-northeast-2', 'cluster_name': 'emr-platform-prod',
             'project_name': 'emr-platform'}), encoding='utf-8')
        self.root = root

    def waiter(self, fake, clock=None):
        clock = clock or Clock()
        return wait_sync.Waiter('prod', root=self.root, command=fake, sleep=clock.sleep, now=clock.now,
                                out=io.StringIO())

    def script(self):
        """The shell script exactly as send-command hands it to the Bastion."""
        fake = FakeAws([green()])
        self.waiter(fake).run()
        sent = fake.sent()[0]
        return '\n'.join(json.loads(sent[sent.index('--parameters') + 1])['commands'])


class WaitTests(Base):
    def test_everything_green_returns_at_once(self):
        fake = FakeAws([green()])
        waiter = self.waiter(fake)
        self.assertEqual(waiter.run(), 0)
        self.assertEqual(len(fake.sent()), 1)
        self.assertIn('4/4 Synced and Healthy', waiter.out.getvalue())

    def test_a_green_root_alone_is_not_done(self):
        early = [app('root')]
        fake = FakeAws([early, early, green()])
        waiter = self.waiter(fake)
        self.assertEqual(waiter.run(), 0)
        self.assertEqual(len(fake.sent()), 3)
        self.assertIn('root has not listed its child Applications yet', waiter.out.getvalue())

    def test_children_named_by_root_but_not_created_keep_it_waiting(self):
        partial = [app('root', children=CHILDREN), app('bitcomputer')]
        fake = FakeAws([partial, green()])
        waiter = self.waiter(fake)
        self.assertEqual(waiter.run(), 0)
        self.assertIn('platform-karpenter (not created)', waiter.out.getvalue())

    def test_progress_is_printed_only_when_it_changes(self):
        slow = [app('root', children=CHILDREN), app('bitcomputer', 'OutOfSync', 'Progressing'),
                *[app(name) for name in CHILDREN[1:]]]
        fake = FakeAws([slow, slow, slow, green()])
        waiter = self.waiter(fake)
        waiter.run()
        self.assertEqual(waiter.out.getvalue().count('waiting on bitcomputer (OutOfSync/Progressing)'), 1)

    def test_the_deadline_reports_what_is_stuck(self):
        stuck = [app('root', children=CHILDREN),
                 app('bitcomputer', 'OutOfSync', 'Degraded', phase='Failed',
                     message='one or more objects failed to apply',
                     conditions=['ComparisonError: failed to load initial state']),
                 *[app(name) for name in CHILDREN[1:]]]
        waiter = self.waiter(FakeAws([stuck]))
        self.assertEqual(waiter.run(timeout_minutes=2, interval_seconds=30), 1)
        out = waiter.out.getvalue()
        self.assertIn('bitcomputer: sync=OutOfSync health=Degraded phase=Failed', out)
        self.assertIn('operation: one or more objects failed to apply', out)
        self.assertIn('condition: ComparisonError: failed to load initial state', out)
        self.assertNotIn('platform-karpenter: sync', out)
        self.assertIn('Nothing was changed', out)

    def test_only_read_only_kubectl_is_sent(self):
        kubectl = [line for line in self.script().splitlines() if line.lstrip().startswith('kubectl')]
        self.assertEqual(len(kubectl), 1)
        self.assertIn('kubectl -n argocd get applications -o json', kubectl[0])
        # A pipe would hand a failed kubectl to python3 as empty input and lose the hint.
        self.assertNotIn('|', kubectl[0].split('||')[0])

    def test_the_bastion_reducer_runs_on_a_real_application_list(self):
        listing = {'items': [
            {'metadata': {'name': 'root'}, 'status': {
                'sync': {'status': 'Synced'}, 'health': {'status': 'Healthy'},
                'operationState': {'phase': 'Succeeded', 'message': 'successfully synced'},
                'resources': [{'kind': 'Application', 'name': 'bitcomputer'}, {'kind': 'ConfigMap', 'name': 'x'}]}},
            {'metadata': {'name': 'bitcomputer'}, 'status': {
                'sync': {'status': 'OutOfSync'}, 'health': {'status': 'Missing'},
                'conditions': [{'type': 'SyncError', 'message': 'x' * 500}]}},
            {'metadata': {'name': 'fresh'}},
        ]}
        result = subprocess.run([sys.executable, '-c', wait_sync.REDUCE], input=json.dumps(listing),
                                capture_output=True, text=True, check=True)
        rows = {row['name']: row for row in json.loads(result.stdout)}
        self.assertEqual(rows['root']['children'], ['bitcomputer'])
        self.assertEqual(rows['bitcomputer']['health'], 'Missing')
        self.assertEqual(len(rows['bitcomputer']['conditions'][0]), 300)
        self.assertEqual(rows['fresh']['sync'], '')

    def test_the_reducer_survives_shell_single_quoting(self):
        self.assertNotIn("'", wait_sync.REDUCE)
        self.assertNotIn('$', wait_sync.REDUCE)


class FailureTests(Base):
    def test_no_bastion_fails(self):
        with self.assertRaises(wait_sync.SyncError) as caught:
            self.waiter(FakeAws([green()], bastions=0)).run()
        self.assertIn('found 0', str(caught.exception))

    def test_a_failed_ssm_command_carries_its_stderr(self):
        fake = FakeAws(['update-kubeconfig failed'], status='Failed', stderr='AccessDeniedException')
        with self.assertRaises(wait_sync.SyncError) as caught:
            self.waiter(fake).run()
        self.assertIn('AccessDeniedException', str(caught.exception))

    def test_output_without_the_marker_is_not_mistaken_for_no_applications(self):
        with self.assertRaises(wait_sync.SyncError) as caught:
            self.waiter(FakeAws(['something else\n'])).run()
        self.assertIn('never reached kubectl', str(caught.exception))

    def test_a_failed_kubectl_names_the_argo_cd_capability(self):
        fake = FakeAws([f'{wait_sync.READY}\n'], status='Failed',
                       stderr=f'error: the server does not have a resource type "applications"\n{HINT}\n')
        with self.assertRaises(wait_sync.SyncError) as caught:
            self.waiter(fake).run()
        self.assertIn('ended as Failed', str(caught.exception))
        self.assertIn(HINT, str(caught.exception))

    def test_the_hint_survives_long_kubectl_stderr(self):
        noise = '\n'.join(f'E0913 memcache.go:265] couldn\'t get current server API group list: i/o timeout {n}'
                          for n in range(8))
        fake = FakeAws([f'{wait_sync.READY}\n'], status='Failed', stderr=f'{noise}\n{HINT}\n')
        with self.assertRaises(wait_sync.SyncError) as caught:
            self.waiter(fake).run()
        self.assertIn(HINT, str(caught.exception))

    def test_a_cut_off_listing_is_blamed_on_the_ssm_output_limit(self):
        fake = FakeAws([f'{wait_sync.READY}\n{json.dumps(green())[:40]}'])
        with self.assertRaises(wait_sync.SyncError) as caught:
            self.waiter(fake).run()
        self.assertIn('cut short', str(caught.exception))
        self.assertIn('first 24,000 characters', str(caught.exception))


@unittest.skipUnless(BASH and Path(BASH).is_file(), 'bash is not available')
class RemoteScriptTests(Base):
    """Runs the Bastion script under bash with aws, kubectl and python3 stubbed on PATH."""

    def remote(self, kubectl):
        folder = Path(self.temp.name)
        stubs, scratch = folder / 'bin', folder / 'tmp'
        stubs.mkdir()
        scratch.mkdir()
        bodies = {'aws': 'exit 0', 'kubectl': kubectl,
                  'python3': f'exec "{Path(sys.executable).as_posix()}" "$@"'}
        for name, body in bodies.items():
            (stubs / name).write_text(f'#!/bin/sh\n{body}\n', encoding='utf-8', newline='\n')
            (stubs / name).chmod(0o755)
        script = self.script()
        # Stubs go ahead of /usr/local/bin so a runner's real aws or kubectl is never reached.
        self.assertIn('export PATH=/usr/local/bin:', script)
        script = script.replace('export PATH=/usr/local/bin:', f'export PATH="{shell_path(stubs)}":')
        result = subprocess.run([BASH, '--noprofile', '--norc', '-c', script],
                                env=dict(os.environ, TMPDIR=shell_path(scratch)),
                                capture_output=True, text=True, encoding='utf-8')
        self.assertEqual(list(scratch.iterdir()), [], 'the kubectl listing was left behind')
        return result

    def test_a_listing_reaches_the_reducer(self):
        listing = {'items': [{'metadata': {'name': 'root'}, 'status': {
            'sync': {'status': 'Synced'}, 'health': {'status': 'Healthy'},
            'resources': [{'kind': 'Application', 'name': 'bitcomputer'}]}}]}
        result = self.remote(f"cat <<'EOF'\n{json.dumps(listing)}\nEOF")
        self.assertEqual(result.returncode, 0, result.stderr)
        _, body = result.stdout.split(wait_sync.READY, 1)
        self.assertEqual(json.loads(body)[0]['children'], ['bitcomputer'])

    def test_a_failed_kubectl_says_so_instead_of_a_json_error(self):
        result = self.remote('echo "error: the server does not have a resource type applications" >&2\nexit 1')
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout.strip(), wait_sync.READY)
        self.assertIn(HINT, result.stderr)
        self.assertNotIn('Traceback', result.stderr)

    def test_a_failing_reducer_fails_the_command(self):
        result = self.remote('echo not-json')
        self.assertNotEqual(result.returncode, 0)


if __name__ == '__main__':
    unittest.main()
