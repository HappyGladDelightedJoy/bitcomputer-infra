#!/usr/bin/env python3
"""Wait for the first Argo CD sync after bootstrap and say what is stuck if it never lands.

After cluster_bootstrap.py applies the root Application, the platform takes ten to
fifteen minutes to converge - Karpenter alone is not ready for about eight. Until now
a person refreshed the Argo CD console. This polls the Applications through the
Bastion (the cluster endpoint is private) and exits 0 when every one is Synced and
Healthy, or 1 at the deadline with each unfinished Application's sync, health, last
operation message and conditions.

Which Applications to expect comes from the cluster, not from a number written here:
root lists its child Applications in status.resources. Early on only root exists and is
already green, so "every Application I can see is green" would pass too soon.

    python scripts/wait_sync.py --environment prod
    python scripts/wait_sync.py --environment prod --timeout-minutes 30

Read-only: one kubectl get per poll.
"""
import argparse
import json
import os
from pathlib import Path
import string
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
TERMINAL = {'Success', 'Cancelled', 'TimedOut', 'Failed'}
READY = 'wait-sync-kubectl-ready'
# SSM truncates standard output at 24,000 characters and full Application objects
# are far larger, so the Bastion reduces them to the fields that decide readiness.
REDUCE = (
    'import json,sys\n'
    'items=json.load(sys.stdin)["items"]\n'
    'def row(a):\n'
    '    s=a.get("status") or {}\n'
    '    op=s.get("operationState") or {}\n'
    '    return {"name":a["metadata"]["name"],\n'
    '            "sync":(s.get("sync") or {}).get("status",""),\n'
    '            "health":(s.get("health") or {}).get("status",""),\n'
    '            "phase":op.get("phase",""),\n'
    '            "message":(op.get("message") or "")[:300],\n'
    '            "conditions":[(c.get("type","")+": "+(c.get("message") or ""))[:300] for c in s.get("conditions") or []],\n'
    '            "children":sorted(r["name"] for r in s.get("resources") or [] if r.get("kind")=="Application")}\n'
    'print(json.dumps([row(a) for a in items]))\n'
)
# kubectl writes to a file rather than a pipe: piped, a failed kubectl reached python3 as
# empty input and the command failed on a JSON error that hid what was actually missing.
REMOTE = string.Template('''set -u
export HOME=/root
export PATH=/usr/local/bin:$$PATH
aws eks update-kubeconfig --region $region --name $cluster >/dev/null || {
  echo "update-kubeconfig failed for $cluster" >&2
  exit 1
}
echo $ready
listing=$$(mktemp) || exit 1
kubectl -n argocd get applications -o json >"$$listing" || {
  rm -f "$$listing"
  echo "kubectl get applications failed; is the Argo CD capability installed?" >&2
  exit 1
}
python3 -c '$reduce' <"$$listing"
reduced=$$?
rm -f "$$listing"
exit $$reduced
''')


class SyncError(ValueError):
    pass


def require(condition, message):
    if not condition:
        raise SyncError(message)


def run_command(argv):
    env = os.environ.copy()
    env.update(AWS_PAGER='', AWS_EC2_METADATA_DISABLED='true')
    try:
        result = subprocess.run(argv, env=env, check=True, capture_output=True, text=True, encoding='utf-8')
    except subprocess.CalledProcessError as exc:
        raise SyncError(f'{Path(argv[0]).name} {" ".join(argv[1:3])} failed with exit {exc.returncode}') from None
    except OSError as exc:
        raise SyncError(f'{Path(argv[0]).name} could not be started: {exc}') from None
    return result.stdout


def ready(app):
    return app['sync'] == 'Synced' and app['health'] == 'Healthy'


class Waiter:
    def __init__(self, environment='prod', root=ROOT, command=run_command, sleep=time.sleep,
                 now=time.monotonic, out=sys.stdout):
        self.root = Path(root).resolve()
        self._command = command
        self.sleep = sleep
        self.now = now
        self.out = out
        path = self.root / 'deployment' / f'{environment}.json'
        require(path.is_file(), f'Environment configuration is missing: {environment}.json')
        config = json.loads(path.read_text(encoding='utf-8'))
        for key in ('region', 'cluster_name'):
            require(bool(config.get(key)), f'Missing environment input: {key}')
        self.environment = environment
        self.region = config['region']
        self.cluster = config['cluster_name']
        self.prefix = f"{config.get('project_name', 'emr-platform')}-{environment}"

    def say(self, message):
        print(message, file=self.out, flush=True)

    def aws(self, service, operation, *args):
        output = self._command(['aws', service, operation, '--region', self.region, '--output', 'json', *args])
        try:
            return json.loads(output or '{}')
        except ValueError as exc:
            raise SyncError(f'AWS {service} {operation} returned invalid data') from exc

    def bastion(self):
        reservations = self.aws('ec2', 'describe-instances',
                                '--filters', f'Name=tag:Name,Values={self.prefix}-bastion',
                                'Name=instance-state-name,Values=running').get('Reservations', [])
        instances = [instance for reservation in reservations for instance in reservation.get('Instances', [])]
        require(len(instances) == 1, f'Expected exactly one running Bastion, found {len(instances)}')
        return instances[0]['InstanceId']

    def observe(self, instance):
        script = REMOTE.substitute(region=self.region, cluster=self.cluster, ready=READY, reduce=REDUCE)
        command = self.aws('ssm', 'send-command', '--instance-ids', instance,
                           '--document-name', 'AWS-RunShellScript', '--comment', f'wait-sync {self.environment}',
                           '--parameters', json.dumps({'commands': script.splitlines()})).get('Command', {})
        identifier = command.get('CommandId', '')
        require(identifier, 'SSM did not return a command id')
        invocation = {}
        for _ in range(24):
            self.sleep(5)
            invocation = self.aws('ssm', 'get-command-invocation', '--command-id', identifier,
                                  '--instance-id', instance)
            if invocation.get('Status') in TERMINAL:
                break
        else:
            raise SyncError('The Bastion command did not finish within two minutes')
        # The tail, not the head: the remote script's own explanation is the last line it writes.
        problem = ' '.join((invocation.get('StandardErrorContent') or '').split())[-300:]
        require(invocation.get('Status') == 'Success',
                f'The Bastion command ended as {invocation.get("Status")}' + (f': {problem}' if problem else ''))
        output = invocation.get('StandardOutputContent', '')
        require(READY in output, 'The Bastion never reached kubectl' + (f': {problem}' if problem else ''))
        body = output.split(READY, 1)[1].strip()
        try:
            apps = json.loads(body) if body else []
        except ValueError:
            raise SyncError('kubectl output was cut short; SSM keeps only the first 24,000 characters '
                            'of standard output') from None
        require(isinstance(apps, list), 'kubectl output could not be read')
        return apps

    def expected(self, apps):
        root = next((app for app in apps if app['name'] == 'root'), None)
        if root is None:
            return None
        return {'root', *root['children']} if root['children'] else None

    def status(self, apps):
        """(done, line) for one observation."""
        expected = self.expected(apps)
        if expected is None:
            return False, 'root has not listed its child Applications yet'
        seen = {app['name']: app for app in apps}
        missing = sorted(expected - set(seen))
        waiting = [seen[name] for name in sorted(expected & set(seen)) if not ready(seen[name])]
        done = not missing and not waiting
        count = len(expected) - len(missing) - len(waiting)
        parts = [f'{name} (not created)' for name in missing]
        parts += [f'{app["name"]} ({app["sync"] or "?"}/{app["health"] or "?"})' for app in waiting]
        return done, f'{count}/{len(expected)} Synced and Healthy' + (f'; waiting on {", ".join(parts)}' if parts else '')

    def report(self, apps):
        expected = self.expected(apps) or {'root'}
        seen = {app['name']: app for app in apps}
        self.say('\nStill not Synced and Healthy:')
        for name in sorted(expected):
            app = seen.get(name)
            if app is None:
                self.say(f'  {name}: not created - check the root Application and the argocd/ path in git')
                continue
            if ready(app):
                continue
            self.say(f'  {name}: sync={app["sync"] or "?"} health={app["health"] or "?"} phase={app["phase"] or "-"}')
            if app['message']:
                self.say(f'    operation: {app["message"]}')
            for condition in app['conditions']:
                self.say(f'    condition: {condition}')

    def run(self, timeout_minutes=20, interval_seconds=30):
        instance = self.bastion()
        deadline = self.now() + timeout_minutes * 60
        last, apps = None, []
        while True:
            apps = self.observe(instance)
            done, line = self.status(apps)
            if line != last:
                self.say(line)
                last = line
            if done:
                self.say('Every Application is Synced and Healthy.')
                return 0
            if self.now() >= deadline:
                self.report(apps)
                self.say(f'\nGave up after {timeout_minutes} minutes. Nothing was changed.')
                return 1
            self.sleep(interval_seconds)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--environment', default='prod', choices=('dev', 'prod'))
    parser.add_argument('--timeout-minutes', type=int, default=20)
    parser.add_argument('--interval-seconds', type=int, default=30)
    args = parser.parse_args(argv)
    try:
        return Waiter(args.environment).run(args.timeout_minutes, args.interval_seconds)
    except SyncError as exc:
        print(f'Wait failed: {exc}', file=sys.stderr)
        return 2


if __name__ == '__main__':
    sys.exit(main())
