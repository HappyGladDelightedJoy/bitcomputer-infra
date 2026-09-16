#!/usr/bin/env python3
"""Post-build verification for a built environment: the runbook checklist as code.

Every check runs independently and reports its own line, so one failure never
hides the rest. The browser-facing checks send an ``Origin`` header on purpose:
curl omits it, and a request without it answers 401 even when the allow list is
wrong. That is how a broken ``CORS_ALLOWED_ORIGINS`` survived verification on
2026-09-08 and then rejected every browser call with 403.

Those checks use the custom domain named in ``deployment/<env>.json``
(``dns_record_name``), not the CloudFront domain. That is the host a browser
uses and the only origin the allow list carries; the CloudFront domain changes
with every build while the custom domain does not. Right after a rebuild its
record is seconds old, so each browser-facing check is attempted three times,
20 seconds apart, before it counts as failed. An environment without a custom
domain falls back to the CloudFront domain.

The cluster endpoint is private, so workload checks run on the Bastion through
SSM. Only read-only AWS calls and read-only kubectl are issued.

This is a snapshot, not a wait. After a GitOps change lands (a merge, a first
bootstrap), run ``wait_sync.py`` first: until the new pods are Ready the CORS
check can still meet an old pod and answer 403. Right after a merge, make sure
Argo CD has read the new commit first; until it does, the Applications are
Synced and Healthy against the old one and ``wait_sync.py`` returns at once.

    python scripts/wait_sync.py --environment prod
    python scripts/smoke.py --environment prod
"""
import argparse
from collections import Counter
import io
import json
import os
from pathlib import Path
import re
import string
import subprocess
import sys
import time
import urllib.error
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
NAMESPACE = 'bitcomputer'
EXPECTED_TITLE = 'BitComputer EMR'
TAGGING_REGION = 'us-east-1'  # CloudFront tags are global and live here.
TERMINAL = {'Success', 'Cancelled', 'TimedOut', 'Failed'}
# A rolling restart or Karpenter consolidation leaves old pod IPs draining for the
# 300s deregistration delay and new ones initial while health checks start. Both
# are harmless while the group still has a healthy target to serve.
TRANSITIONAL = ('draining', 'initial')

# Runs on the Bastion. jsonpath keeps the output small: SSM truncates a large
# invocation body, and full -o json for every object would cross that limit.
# $-substitution only; kubectl jsonpath braces must survive untouched.
REMOTE = string.Template(r'''set -eu
export HOME=/root
export PATH=/usr/local/bin:$$PATH
aws eks update-kubeconfig --region $region --name $cluster >/dev/null
kubectl -n argocd get applications -o jsonpath='{range .items[*]}application {.metadata.name} {.status.sync.status} {.status.health.status}{"\n"}{end}'
kubectl -n argocd get application root -o jsonpath='{range .status.resources[?(@.kind=="Application")]}child {.name}{"\n"}{end}'
kubectl get nodes -o jsonpath='{range .items[*]}node {.metadata.name} {.status.conditions[?(@.type=="Ready")].status}{"\n"}{end}'
kubectl -n $namespace get pods -o jsonpath='{range .items[*]}pod {.metadata.name} {.status.phase}{"\n"}{end}'
kubectl -n $namespace get jobs -o jsonpath='{range .items[*]}job {.metadata.name} {.status.succeeded}{"\n"}{end}'
''')


HTTP_ATTEMPTS = 3
HTTP_RETRY_SECONDS = 20


class SmokeError(ValueError):
    pass


def require(condition, message):
    if not condition:
        raise SmokeError(message)


def transitional(counts):
    """'2 draining, 1 initial' - empty when no target is between states."""
    return ', '.join(f'{counts[state]} {state}' for state in TRANSITIONAL if counts[state])


def run_command(argv):
    env = os.environ.copy()
    env.update(AWS_PAGER='', AWS_EC2_METADATA_DISABLED='true')
    try:
        result = subprocess.run(argv, env=env, text=True, encoding='utf-8',
                                capture_output=True, check=True)
    except subprocess.CalledProcessError as exc:
        # Keep the status only; AWS error bodies echo identifiers back.
        raise SmokeError(f'{Path(argv[0]).name} {" ".join(argv[1:3])} failed with exit {exc.returncode}') from None
    except OSError as exc:
        raise SmokeError(f'{Path(argv[0]).name} could not be started: {exc}') from None
    return result.stdout


def fetch(url, headers=None):
    """Return (status, body, headers). Redirects are never followed - the hop is the check.

    The headers are returned as the mapping urllib built, not a plain dict: it
    looks keys up case-insensitively. CloudFront answers with a lowercase
    ``location``, and a dict copy would report the redirect as having no target.
    """
    request = urllib.request.Request(url, method='GET')
    request.add_header('User-Agent', 'bitcomputer-smoke')
    for name, value in (headers or {}).items():
        request.add_header(name, value)

    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *args, **kwargs):
            return None

    opener = urllib.request.build_opener(NoRedirect)
    try:
        with opener.open(request, timeout=20) as response:
            return response.status, response.read(65536).decode('utf-8', 'replace'), response.headers
    except urllib.error.HTTPError as error:
        return error.code, error.read(65536).decode('utf-8', 'replace'), error.headers
    except OSError as exc:
        raise SmokeError(f'Request to {url} failed: {exc}') from None


class Smoke:
    def __init__(self, environment, root=ROOT, command=run_command, http=fetch,
                 sleep=time.sleep, out=sys.stdout):
        self.root = Path(root).resolve()
        self._command = command
        self._http = http
        self.sleep = sleep
        self.out = out
        self.results = []
        path = self.root / 'deployment' / f'{environment}.json'
        require(path.is_file(), f'Environment configuration is missing: {environment}.json')
        try:
            self.config = json.loads(path.read_text(encoding='utf-8'))
        except (ValueError, OSError) as exc:
            raise SmokeError('Invalid environment configuration') from exc
        for key in ('region', 'cluster_name'):
            require(bool(self.config.get(key)), f'Missing environment input: {key}')
        self.environment = environment
        self.region = self.config['region']
        self.cluster = self.config['cluster_name']
        self.prefix = f"{self.config.get('project_name', 'emr-platform')}-{environment}"

    # --- boundaries -------------------------------------------------------
    def aws(self, service, operation, *args, region=None):
        output = self._command(['aws', service, operation, '--region', region or self.region,
                                '--output', 'json', *args])
        try:
            return json.loads(output or '{}')
        except ValueError as exc:
            raise SmokeError(f'AWS {service} {operation} returned invalid data') from exc

    def record(self, name, ok, detail):
        self.results.append((name, bool(ok), detail))
        print(f'{"ok  " if ok else "FAIL"} {name}: {detail}', file=self.out)
        return bool(ok)

    def check(self, name, function):
        """A check that cannot run is a failure, not a crash that hides the rest."""
        try:
            return function()
        except SmokeError as exc:
            return self.record(name, False, str(exc))

    # --- discovery --------------------------------------------------------
    def browser_host(self, override=''):
        """The host a browser would use: the custom domain when the build has one.

        The allow list names that domain alone, so asking the CloudFront domain
        would answer 403 and report a CORS failure no browser would ever see.
        """
        if override:
            require(re.fullmatch(r'[a-z0-9][a-z0-9.-]{2,252}', override) is not None, 'Invalid domain')
            return override
        record = (self.config.get('dns_record_name') or '').strip()
        if not record:
            return self.domain()
        require(re.fullmatch(r'[a-z0-9][a-z0-9.-]{2,252}', record) is not None,
                'Invalid dns_record_name in the environment configuration')
        return record

    def domain(self, override=''):
        if override:
            require(re.fullmatch(r'[a-z0-9][a-z0-9.-]{2,252}', override) is not None, 'Invalid domain')
            return override
        resources = self.aws('resourcegroupstaggingapi', 'get-resources',
                             '--resource-type-filters', 'cloudfront:distribution',
                             '--tag-filters', f'Key=Name,Values={self.prefix}-cloudfront',
                             region=TAGGING_REGION).get('ResourceTagMappingList', [])
        require(len(resources) == 1,
                f'Expected exactly one tagged CloudFront distribution, found {len(resources)}')
        identifier = resources[0].get('ResourceARN', '').rsplit('/', 1)[-1]
        require(re.fullmatch(r'[A-Z0-9]{5,}', identifier) is not None, 'CloudFront distribution ARN is malformed')
        distribution = self.aws('cloudfront', 'get-distribution', '--id', identifier,
                                region=TAGGING_REGION).get('Distribution', {})
        name = distribution.get('DomainName', '')
        require(name.endswith('.cloudfront.net'), 'CloudFront domain is missing')
        return name

    def bastion(self):
        reservations = self.aws('ec2', 'describe-instances',
                                '--filters', f'Name=tag:Name,Values={self.prefix}-bastion',
                                'Name=instance-state-name,Values=running').get('Reservations', [])
        instances = [instance for reservation in reservations for instance in reservation.get('Instances', [])]
        require(len(instances) == 1, f'Expected exactly one running Bastion, found {len(instances)}')
        return instances[0]['InstanceId']

    # --- checks -----------------------------------------------------------
    def cluster_active(self):
        cluster = self.aws('eks', 'describe-cluster', '--name', self.cluster).get('cluster', {})
        status = cluster.get('status')
        return self.record('cluster', status == 'ACTIVE', f'{self.cluster} is {status}')

    def alb_targets(self):
        balancers = self.aws('elbv2', 'describe-load-balancers').get('LoadBalancers', [])
        internal = [lb['LoadBalancerArn'] for lb in balancers if lb.get('Scheme') == 'internal']
        require(internal, 'No internal load balancer exists; the Gateway has not created one')
        owned = []
        for arn in internal:
            descriptions = self.aws('elbv2', 'describe-tags', '--resource-arns', arn).get('TagDescriptions', [])
            pairs = {tag['Key']: tag['Value'] for description in descriptions for tag in description.get('Tags', [])}
            if pairs.get('elbv2.k8s.aws/cluster') == self.cluster:
                owned.append(arn)
        require(len(owned) == 1, f'Expected exactly one cluster-owned internal ALB, found {len(owned)}')
        groups = self.aws('elbv2', 'describe-target-groups', '--load-balancer-arn', owned[0]).get('TargetGroups', [])
        require(groups, 'The ALB has no target group')
        problems, counts = [], Counter()
        for group in groups:
            name = group['TargetGroupName']
            health = self.aws('elbv2', 'describe-target-health', '--target-group-arn',
                              group['TargetGroupArn']).get('TargetHealthDescriptions', [])
            require(health, f'Target group {name} has no registered target')
            states = [entry.get('TargetHealth', {}).get('State') for entry in health]
            counts.update(states)
            bad = [f'{name}={state}' for state in states if state != 'healthy' and state not in TRANSITIONAL]
            if bad:
                problems += bad
            elif 'healthy' not in states:
                problems.append(f'{name} has no healthy target ({transitional(Counter(states))})')
        if problems:
            return self.record('alb targets', False, ', '.join(problems))
        waiting = transitional(counts)
        return self.record('alb targets', True,
                           f"{counts['healthy']} targets healthy" + (f', {waiting}' if waiting else ''))

    def retrying(self, check):
        """Attempt a browser-facing check a few times; report the last attempt only.

        A rebuild creates the DNS record moments before this runs, so the first
        answer can be a resolver miss rather than a broken deployment. Earlier
        attempts are kept out of the result list so one check stays one line.
        """
        for attempt in range(1, HTTP_ATTEMPTS + 1):
            last = attempt == HTTP_ATTEMPTS
            held_results, held_out = self.results, self.out
            self.results, self.out = [], io.StringIO()
            try:
                passed = check()
            except SmokeError:
                self.results, self.out = held_results, held_out
                if last:
                    raise
            else:
                attempted, transcript = self.results, self.out.getvalue()
                self.results, self.out = held_results, held_out
                if passed or last:
                    self.results += attempted
                    self.out.write(transcript)
                    return passed
            print(f'retrying in {HTTP_RETRY_SECONDS}s', file=self.out)
            self.sleep(HTTP_RETRY_SECONDS)
        return False

    def entrypoint(self, domain):
        status, _, headers = self._http(f'https://{domain}/')
        location = headers.get('Location', '')
        self.record('/ redirect', status == 307 and location.endswith('/login'),
                    f'{status} to {location or "(no Location)"}')
        status, body, _ = self._http(f'https://{domain}/login')
        return self.record('/login', status == 200 and EXPECTED_TITLE in body,
                           f'{status}, title {"found" if EXPECTED_TITLE in body else "missing"}')

    def cors(self, domain):
        """401 means the origin was allowed and only authentication is missing.

        403 is the CORS rejection. Sending Origin is the whole point: without it
        a wrong allow list still answers 401 and this check would pass falsely.
        """
        status, _, _ = self._http(f'https://{domain}/api/csrf', {'Origin': f'https://{domain}'})
        detail = {401: 'origin allowed', 403: 'CORS is blocking this origin'}.get(status, 'unexpected status')
        return self.record('/api/csrf with Origin', status == 401, f'{status}, {detail}')

    def workloads(self):
        instance = self.bastion()
        script = REMOTE.substitute(region=self.region, cluster=self.cluster, namespace=NAMESPACE)
        command = self.aws('ssm', 'send-command', '--instance-ids', instance,
                           '--document-name', 'AWS-RunShellScript',
                           '--comment', f'smoke {self.environment}',
                           '--parameters', json.dumps({'commands': script.splitlines()})).get('Command', {})
        identifier = command.get('CommandId', '')
        require(identifier, 'SSM did not return a command id')
        invocation = {}
        for _ in range(60):
            self.sleep(5)
            invocation = self.aws('ssm', 'get-command-invocation', '--command-id', identifier,
                                  '--instance-id', instance)
            if invocation.get('Status') in TERMINAL:
                break
        else:
            raise SmokeError('The Bastion command did not finish within five minutes')
        require(invocation.get('Status') == 'Success',
                f"The Bastion command ended as {invocation.get('Status')}; open that SSM invocation for the reason")
        return self.report(invocation.get('StandardOutputContent', ''))

    def report(self, output):
        rows = [line.split() for line in output.splitlines() if line.strip()]
        applications = [row for row in rows if row[0] == 'application']
        synced = [row for row in applications if row[2:4] == ['Synced', 'Healthy']]
        # The expected set comes from root's child list, as in wait_sync.py: a number written
        # here goes stale the moment bitcomputer-gitops adds or removes an Application.
        children = {row[1] for row in rows if row[0] == 'child' and len(row) > 1}
        expected = {'root', *children}
        missing = sorted(expected - {row[1] for row in applications})
        self.record('argocd applications',
                    bool(children) and not missing and len(synced) == len(applications),
                    f'{len(synced)}/{len(applications)} Synced+Healthy, expected {len(expected)}'
                    + (f'; missing {", ".join(missing)}' if missing else ''))
        nodes = [row for row in rows if row[0] == 'node']
        ready = [row for row in nodes if row[2:3] == ['True']]
        self.record('nodes', nodes and len(ready) == len(nodes), f'{len(ready)}/{len(nodes)} Ready')
        pods = [row for row in rows if row[0] == 'pod']
        stalled = [row[1] for row in pods if row[2:3] and row[2] not in ('Running', 'Succeeded')]
        self.record('pods', pods and not stalled,
                    f'{len(pods)} pods running' if not stalled else 'not running: ' + ', '.join(stalled))
        jobs = [row for row in rows if row[0] == 'job']
        incomplete = [row[1] for row in jobs if len(row) < 3 or row[2] in ('<none>', '0')]
        return self.record('jobs', jobs and not incomplete,
                           f'{len(jobs)} jobs complete' if not incomplete else 'incomplete: ' + ', '.join(incomplete))

    # --- entry point ------------------------------------------------------
    def run(self, domain_override='', skip_workloads=False):
        self.check('cluster', self.cluster_active)
        self.check('alb targets', self.alb_targets)
        try:
            host = self.browser_host(domain_override)
        except SmokeError as exc:
            self.record('cloudfront', False, str(exc))
        else:
            self.record('cloudfront', True, host)
            self.check('/login', lambda: self.retrying(lambda: self.entrypoint(host)))
            self.check('/api/csrf with Origin', lambda: self.retrying(lambda: self.cors(host)))
        if not skip_workloads:
            self.check('workloads', self.workloads)
        failed = [name for name, ok, _ in self.results if not ok]
        print(f'\n{len(self.results) - len(failed)}/{len(self.results)} checks passed', file=self.out)
        if failed:
            print('Failed: ' + ', '.join(failed), file=self.out)
        print('Not covered here: terraform plan must separately report No changes, and a person '
              'should sign in through a browser once.', file=self.out)
        return 1 if failed else 0


def main(argv=None):
    parser = argparse.ArgumentParser(description='Verify a built environment against the runbook checklist')
    parser.add_argument('--environment', default='prod', choices=('dev', 'prod'))
    parser.add_argument('--domain', default='',
                        help='Host for the browser-facing checks; deployment config or CloudFront tags when omitted')
    parser.add_argument('--skip-workloads', action='store_true', help='Skip the Bastion SSM cluster checks')
    args = parser.parse_args(argv)
    try:
        return Smoke(args.environment).run(args.domain, args.skip_workloads)
    except SmokeError as exc:
        print(f'::error::{exc}', file=sys.stderr)
        return 2


if __name__ == '__main__':
    sys.exit(main())
