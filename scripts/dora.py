#!/usr/bin/env python3
"""Publish deployment frequency and change lead time to Datadog.

Two of the four DORA metrics. The other two - change failure rate and time to
restore - need a rollback and incident convention that does not exist yet, so
they are deliberately absent rather than approximated.

A deployment here is one completed Argo CD sync of the ``bitcomputer``
Application: ``operationState.phase`` Succeeded, the Application Synced and
Healthy, and ``syncResult`` naming the gitops commit that was applied.

Four things about that reading are easy to get wrong and are the reason this
file is longer than it looks like it should be.

* ``status.sync.revision(s)`` is the revision the last *comparison* ran against
  and moves on every refresh; ``operationState`` only moves when a sync actually
  runs. Reading a revision from one and a finish time from the other pairs a
  commit with another commit's clock. A gitops commit that leaves the rendered
  manifests unchanged - a comment, or a chart edit that the OCI chart reference
  ignores - moves the comparison revision without any sync at all. So the
  revision comes from ``syncResult`` and must equal the compared revision.
* Datadog drops series points older than one hour and still answers 202, so a
  late run would move the cursor over a deployment that was never stored. Points
  outside that window are submitted at collection time and tagged ``late:true``
  instead of being lost silently. The event keeps the true completion time.
* ``commit.author.date`` on a squash merge is the merge time, not when the work
  was written. Lead time starts at the first commit of the pull request that
  carried the change, and falls back to the commit itself for a direct push.
* CI only builds the services a change touched and the promotion PR only bumps
  that one image, so the ``bitcomputer`` namespace can hold more than one image
  tag between builds that touch every service. That is not a half-finished
  rollout - every tag present already belongs to a deployment that happened -
  so a mixed set of tags is not refused; the newest one by committer date is
  the one this sync actually rolled out.

Idempotency is a cursor in SSM Parameter Store, not the Datadog
``aggregation_key``: that key groups events for correlation, it does not drop a
duplicate post, and metrics ignore it entirely. Publishing happens before the
cursor moves, so a crash in between repeats a deployment rather than losing it.
"""
import argparse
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
from datetime import datetime, timezone

ROOT = Path(__file__).resolve().parents[1]
TERMINAL = {'Success', 'Cancelled', 'TimedOut', 'Failed'}
SHA = re.compile(r'[0-9a-f]{40}')
IMAGE_TAG = re.compile(r'sha-([0-9a-f]{7,40})')
READY = 'ready'
ABSENT = 'absent'
# Datadog rejects series points more than one hour old. Stay well inside it:
# the run itself takes minutes, and the margin is what keeps a normal run honest.
LATE_AFTER = 3000
FUTURE_SKEW = 300
DEFAULTS = {
    'dora_application': 'bitcomputer',
    'dora_namespace': 'bitcomputer',
    'dora_app_repository': 'HappyGladDelightedJoy/bitcomputer-emr',
}

# Runs on the Bastion; the cluster endpoint is private. Every call is read-only.
# kubectl exits non-zero on a missing jsonpath key and one absent field must not
# abort the rest, so this runs without set -e and each field is printed with its
# own prefix. update-kubeconfig is the exception: without it every later line
# would fail for the same hidden reason, so it exits and the caller reports the
# captured stderr. The READY marker separates "kubectl never ran" from "the
# Application has no such field". The ABSENT marker separates "the Application
# has not been created yet" - a build that granted the Bastion access but has not
# bootstrapped Argo CD - from "the Application has never synced".
REMOTE = string.Template(r'''set -u
export HOME=/root
export PATH=/usr/local/bin:$$PATH
aws eks update-kubeconfig --region $region --name $cluster >/dev/null || {
  echo "update-kubeconfig failed for $cluster" >&2
  exit 1
}
echo $ready
kubectl -n argocd get application $application -o name >/dev/null || echo $absent
printf 'compared '; kubectl -n argocd get application $application -o jsonpath='{range .status.sync.revisions[*]}{@} {end}'; printf '\n'
printf 'compared '; kubectl -n argocd get application $application -o jsonpath='{.status.sync.revision}'; printf '\n'
printf 'applied '; kubectl -n argocd get application $application -o jsonpath='{range .status.operationState.syncResult.revisions[*]}{@} {end}'; printf '\n'
printf 'applied '; kubectl -n argocd get application $application -o jsonpath='{.status.operationState.syncResult.revision}'; printf '\n'
printf 'phase '; kubectl -n argocd get application $application -o jsonpath='{.status.operationState.phase}'; printf '\n'
printf 'sync '; kubectl -n argocd get application $application -o jsonpath='{.status.sync.status}'; printf '\n'
printf 'health '; kubectl -n argocd get application $application -o jsonpath='{.status.health.status}'; printf '\n'
printf 'finished '; kubectl -n argocd get application $application -o jsonpath='{.status.operationState.finishedAt}'; printf '\n'
kubectl -n $namespace get deployments -o jsonpath='{range .items[*]}image {.spec.template.spec.containers[0].image}{"\n"}{end}'
''')


class DoraError(ValueError):
    pass


def require(condition, message):
    if not condition:
        raise DoraError(message)


def run_command(argv):
    env = os.environ.copy()
    env.update(AWS_PAGER='', AWS_EC2_METADATA_DISABLED='true')
    try:
        result = subprocess.run(argv, env=env, text=True, encoding='utf-8',
                                capture_output=True, check=True)
    except subprocess.CalledProcessError as exc:
        raise DoraError(f'{Path(argv[0]).name} {" ".join(argv[1:3])} failed with exit {exc.returncode}') from None
    except OSError as exc:
        raise DoraError(f'{Path(argv[0]).name} could not be started: {exc}') from None
    return result.stdout


def send(method, url, headers, body=None):
    """Return (status, text). Never raises for an HTTP status - the caller decides."""
    payload = json.dumps(body).encode('utf-8') if body is not None else None
    request = urllib.request.Request(url, data=payload, method=method)
    request.add_header('User-Agent', 'bitcomputer-dora')
    if payload is not None:
        request.add_header('Content-Type', 'application/json')
    for name, value in headers.items():
        request.add_header(name, value)
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            return response.status, response.read(262144).decode('utf-8', 'replace')
    except urllib.error.HTTPError as error:
        return error.code, error.read(65536).decode('utf-8', 'replace')
    except OSError as exc:
        # The message can carry a host but never a credential.
        raise DoraError(f'{method} request failed: {exc}') from None


def moment(text, field):
    """Parse an RFC 3339 timestamp into an aware datetime."""
    require(bool(text), f'{field} is empty')
    try:
        stamp = datetime.fromisoformat(text.replace('Z', '+00:00'))
    except ValueError:
        raise DoraError(f'{field} is not a timestamp: {text}') from None
    require(stamp.tzinfo is not None, f'{field} carries no time zone: {text}')
    return stamp


def commits_of(values):
    """The 40-hex entries of a revision list. A chart version is not a commit."""
    return sorted({value for value in values if SHA.fullmatch(value)})


class Dora:
    def __init__(self, environment='prod', root=ROOT, command=run_command, http=send,
                 sleep=time.sleep, clock=time.time, environ=None, out=sys.stdout):
        self.root = Path(root).resolve()
        self._command = command
        self._http = http
        self.sleep = sleep
        self.clock = clock
        self.environ = os.environ if environ is None else environ
        self.out = out
        path = self.root / 'deployment' / f'{environment}.json'
        require(path.is_file(), f'Environment configuration is missing: {environment}.json')
        try:
            config = json.loads(path.read_text(encoding='utf-8'))
        except (ValueError, OSError) as exc:
            raise DoraError('Invalid environment configuration') from exc
        for key in ('region', 'cluster_name'):
            require(bool(config.get(key)), f'Missing environment input: {key}')
        self.environment = environment
        self.region = config['region']
        self.cluster = config['cluster_name']
        self.project = config.get('project_name', 'emr-platform')
        self.prefix = f'{self.project}-{environment}'
        self.application = config.get('dora_application') or DEFAULTS['dora_application']
        self.namespace = config.get('dora_namespace') or DEFAULTS['dora_namespace']
        self.repository = config.get('dora_app_repository') or DEFAULTS['dora_app_repository']
        self.cursor_name = f'/{self.project}/{environment}/dora/last-deploy'

    # --- boundaries -------------------------------------------------------
    def aws(self, service, operation, *args):
        output = self._command(['aws', service, operation, '--region', self.region,
                                '--output', 'json', *args])
        try:
            return json.loads(output or '{}')
        except ValueError as exc:
            raise DoraError(f'AWS {service} {operation} returned invalid data') from exc

    def secret(self, name):
        value = self.environ.get(name, '')
        require(bool(value), f'{name} is not set')
        return value

    def say(self, message):
        print(message, file=self.out)

    # --- observation ------------------------------------------------------
    def standing(self):
        """Whether the cluster exists and is ACTIVE. prod is torn down between builds.

        The schedule runs every 30 minutes whether or not anything is deployed. A
        missing cluster is the normal state between builds, not a failure - without
        this the job fails 48 times a day while prod is down. A cluster that is still
        CREATING or already DELETING is the same window seen from inside, so it is
        excused too. UPDATING keeps serving the API and is observed. Any other status,
        FAILED above all, is a fault and still fails. Says why when it answers no.
        """
        clusters = self.aws('eks', 'list-clusters').get('clusters', [])
        if self.cluster not in clusters:
            self.say(f'cluster {self.cluster} does not exist; the environment is torn down, nothing to observe')
            return False
        status = self.aws('eks', 'describe-cluster', '--name', self.cluster).get('cluster', {}).get('status', '')
        if status in ('CREATING', 'PENDING', 'DELETING'):
            self.say(f'cluster {self.cluster} is {status}; a build or teardown is in progress, nothing to observe')
            return False
        require(status in ('ACTIVE', 'UPDATING'),
                f'cluster {self.cluster} is {status or "(no status)"}; it is neither being built nor usable')
        return True

    def granted(self):
        """Whether the Bastion role holds an access entry on the cluster.

        enable_bastion_cluster_access is a later build stage than the cluster and an
        earlier teardown stage, so an ACTIVE cluster without the entry is still that
        window. Checked before the Bastion lookup: only past this point is a cluster
        without exactly one running Bastion a failure.
        """
        entries = self.aws('eks', 'list-access-entries', '--cluster-name', self.cluster).get('accessEntries', [])
        role = f':role/{self.prefix}-bastion'
        if any(str(entry).endswith(role) for entry in entries):
            return True
        self.say(f'Bastion cluster access is not granted yet on {self.cluster}; '
                 'a build or teardown is in progress, nothing to observe')
        return False

    def bastion(self):
        reservations = self.aws('ec2', 'describe-instances',
                                '--filters', f'Name=tag:Name,Values={self.prefix}-bastion',
                                'Name=instance-state-name,Values=running').get('Reservations', [])
        instances = [instance for reservation in reservations for instance in reservation.get('Instances', [])]
        require(len(instances) == 1, f'Expected exactly one running Bastion, found {len(instances)}')
        return instances[0]['InstanceId']

    def observe(self):
        instance = self.bastion()
        script = REMOTE.substitute(region=self.region, cluster=self.cluster, ready=READY, absent=ABSENT,
                                   application=self.application, namespace=self.namespace)
        command = self.aws('ssm', 'send-command', '--instance-ids', instance,
                           '--document-name', 'AWS-RunShellScript',
                           '--comment', f'dora {self.environment}',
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
            raise DoraError('The Bastion command did not finish within five minutes')
        status = invocation.get('Status')
        # Without the remote stderr the operator sees a parsing complaint and has
        # to open the SSM console to learn it was a permission or naming problem.
        problem = ' '.join((invocation.get('StandardErrorContent') or '').split())[:300]
        require(status == 'Success',
                f'The Bastion command ended as {status}'
                + (f': {problem}' if problem else '; open that SSM invocation for the reason'))
        return self.reading(invocation.get('StandardOutputContent', ''), problem)

    def reading(self, output, problem=''):
        """Turn the Bastion output into the facts a deployment is made of.

        Returns a reason string instead when there is nothing to observe yet: the
        Application has not been created, or it has not finished its first sync.
        """
        # Looked for first: every field after it failed for the same reason, and
        # the parsing below would report that as a sync that never happened.
        if any(line.split()[:1] == [ABSENT] for line in output.splitlines()):
            return 'has not been created yet; the build has not bootstrapped Argo CD'
        fields, images, ready = {}, [], False
        for line in output.splitlines():
            parts = line.split()
            if not parts:
                continue
            if parts[0] == READY:
                ready = True
            elif parts[0] == 'image':
                images.extend(parts[1:])
            else:
                fields.setdefault(parts[0], []).extend(parts[1:])
        require(ready, 'The Bastion never reached kubectl'
                + (f': {problem}' if problem else '; the kubeconfig step did not report'))
        # A freshly bootstrapped Application syncs for about fifteen minutes before it
        # records any operation. No operation phase and no applied commit is that
        # window; an operation that ran without a commit is still a fault below.
        if not fields.get('phase') and not commits_of(fields.get('applied', [])):
            return 'has not finished its first sync yet'

        def single(key, what):
            found = commits_of(fields.get(key, []))
            require(len(found) == 1,
                    f'Expected exactly one {what} gitops commit on {self.application}, found {len(found)}'
                    + ('; the Application may never have been synced' if not found else ''))
            return found[0]

        applied = single('applied', 'applied')
        compared = single('compared', 'compared')
        # CI only builds the services a change touched and the promotion PR only
        # bumps that one image, so the namespace can carry more than one tag
        # between builds that touch every service. That is not a half-finished
        # rollout - every tag present belongs to a deployment that already
        # happened - so it is not refused here; run() picks the newest one.
        tags = sorted({match.group(1) for image in images for match in [IMAGE_TAG.search(image)] if match})
        require(tags, f'Expected at least one image tag across {self.namespace} deployments, found 0')

        def word(key):
            values = fields.get(key, [])
            return values[0] if values else ''

        return {
            'revision': applied,
            'compared': compared,
            'tags': tags,
            'commit': tags[0] if len(tags) == 1 else None,
            'phase': word('phase'),
            'sync': word('sync'),
            'health': word('health'),
            'finished_at': word('finished'),
        }

    # --- cursor -----------------------------------------------------------
    def cursor(self):
        """The last revision published. get-parameters (plural) reports a missing
        name in InvalidParameters instead of failing, so absence is not an error."""
        result = self.aws('ssm', 'get-parameters', '--names', self.cursor_name)
        for parameter in result.get('Parameters', []):
            try:
                return json.loads(parameter.get('Value') or '{}')
            except ValueError:
                raise DoraError('The DORA cursor holds invalid data; delete the parameter to reset') from None
        return {}

    def remember(self, reading):
        self.aws('ssm', 'put-parameter', '--name', self.cursor_name, '--type', 'String', '--overwrite',
                 '--value', json.dumps({'revision': reading['revision'],
                                        'commit': reading['commit'],
                                        'finished_at': reading['finished_at']}))

    # --- lead time --------------------------------------------------------
    def github(self, path, optional=False):
        """optional=True turns an authorisation failure into None so a missing
        permission costs the precision of the lead time, not the whole metric."""
        status, body = self._http(
            'GET', f'https://api.github.com{path}',
            {'Authorization': f'Bearer {self.secret("DORA_GITHUB_TOKEN")}',
             'Accept': 'application/vnd.github+json',
             'X-GitHub-Api-Version': '2022-11-28'})
        if optional and status in (401, 403, 404):
            self.say(f'warning: GitHub answered {status} for {path}; the App is missing '
                     'Pull requests: read, so the lead time falls back to the commit itself')
            return None
        require(status == 200,
                f'GitHub answered {status} for {path}; check the App installation on {self.repository}')
        try:
            return json.loads(body)
        except ValueError:
            raise DoraError(f'GitHub returned an unexpected body for {path}') from None

    def authored(self, commit):
        """When the change was written. A squash merge rewrites the commit's own
        author date to the merge time, so the pull request's first commit is the
        honest start of the DORA clock. A direct push has no pull request."""
        pulls = self.github(f'/repos/{self.repository}/commits/{commit}/pulls', optional=True) or []
        merged = [pull for pull in pulls if isinstance(pull, dict) and pull.get('merged_at')]
        chosen = (merged or [pull for pull in pulls if isinstance(pull, dict)] or [None])[0]
        if chosen and chosen.get('number'):
            number = chosen['number']
            history = self.github(f'/repos/{self.repository}/pulls/{number}/commits?per_page=100',
                                  optional=True)
            if history and isinstance(history[0], dict):
                date = (history[0].get('commit') or {}).get('author', {}).get('date')
                if date:
                    return moment(date, 'first commit of the pull request'), f'first commit of #{number}'
        head = self.github(f'/repos/{self.repository}/commits/{commit}')
        try:
            date = head['commit']['author']['date']
        except (KeyError, TypeError):
            raise DoraError('GitHub returned an unexpected commit body') from None
        return moment(date, 'commit author date'), 'the commit itself'

    def newest(self, tags):
        """Which of several image tags left in the namespace is this deployment.

        A partial build only bumps the services it changed, so the older tags
        left behind were already counted by the deployments that put them there;
        the newest one - by committer date, since that is what moves when a
        commit lands rather than when it was authored - is the one this sync
        actually rolled out.
        """
        dated = []
        for tag in tags:
            commit = self.github(f'/repos/{self.repository}/commits/{tag}')
            try:
                date = commit['commit']['committer']['date']
            except (KeyError, TypeError):
                raise DoraError(f'GitHub returned an unexpected commit body for sha-{tag}') from None
            dated.append((moment(date, f'committer date for sha-{tag}'), tag))
        latest = max(when for when, _ in dated)
        winners = sorted(tag for when, tag in dated if when == latest)
        require(len(winners) == 1,
                f'{len(tags)} image tags in {self.namespace} deployments; the newest '
                f'{len(winners)} share a committer date, cannot tell which one is this deployment')
        self.say(f'{len(tags)} image tags in deployments; sha-{winners[0]} is the newest '
                 'and counts as this deployment')
        return winners[0]

    # --- publication ------------------------------------------------------
    def datadog(self, path, body):
        site = self.environ.get('DD_SITE') or 'datadoghq.com'
        require(re.fullmatch(r'[a-z0-9][a-z0-9.-]{2,60}', site) is not None, f'DD_SITE is malformed: {site}')
        status, text = self._http('POST', f'https://api.{site}{path}',
                                  {'DD-API-KEY': self.secret('DD_API_KEY')}, body)
        require(status in (200, 201, 202), f'Datadog answered {status} for {path}: {text[:200]}')

    def point_time(self, finished):
        """Series points older than an hour are accepted with 202 and dropped.

        Submitting a late point at collection time keeps the deployment in the
        metric and says so with a tag, which is worse data than the exact time
        and far better than a deployment that silently never existed.
        """
        happened = int(finished.timestamp())
        age = self.clock() - happened
        require(age > -FUTURE_SKEW,
                f'The deployment finished {int(-age)} s in the future; check the Bastion clock')
        if age <= LATE_AFTER:
            return happened, []
        self.say(f'warning: the deployment finished {int(age)} s ago, past the Datadog ingestion '
                 'window; the metric points carry the collection time and late:true')
        return int(self.clock()), ['late:true']

    def publish(self, reading, lead_seconds, finished):
        happened = int(finished.timestamp())
        stamp, late = self.point_time(finished)
        tags = [f'env:{self.environment}', f'service:{self.application}',
                f'sha:{reading["commit"]}', f'revision:{reading["revision"]}']
        self.datadog('/api/v1/events', {
            'title': f'deploy {self.environment} sha-{reading["commit"]}',
            'text': (f'{self.application} synced gitops {reading["revision"][:12]} '
                     f'and became Healthy. Lead time {lead_seconds} s.'),
            'date_happened': happened,
            'aggregation_key': reading['revision'],
            'alert_type': 'success',
            'source_type_name': 'my_apps',
            'tags': tags + ['result:success'] + late,
        })
        self.datadog('/api/v1/series', {'series': [
            {'metric': 'emr.deploy.count', 'type': 'count',
             'points': [[stamp, 1]], 'tags': late},
            {'metric': 'emr.deploy.lead_time_seconds', 'type': 'gauge',
             'points': [[stamp, lead_seconds]], 'tags': tags + late},
        ]})

    # --- entry point ------------------------------------------------------
    def run(self, dry_run=False):
        if not self.standing() or not self.granted():
            return 0
        reading = self.observe()
        if isinstance(reading, str):
            self.say(f'Application {self.application} {reading}; nothing to observe')
            return 0
        # 태그가 여럿이면 어느 것이 이 배포인지는 커서 비교 뒤 newest() 가 정한다.
        images = (f'image sha-{reading["commit"]}' if reading['commit']
                  else 'image tags ' + ', '.join(f'sha-{tag}' for tag in reading['tags']))
        self.say(f'observed {self.application} applied {reading["revision"][:12]} '
                 f'{images} {reading["phase"]}/{reading["sync"]}/{reading["health"]}')

        if (reading['sync'], reading['health']) != ('Synced', 'Healthy'):
            # Not a deployment yet. A failed sync belongs to change failure rate,
            # which this script deliberately does not measure.
            self.say('not Synced and Healthy; nothing to publish')
            return 0
        if reading['phase'] != 'Succeeded':
            self.say(f'the last sync ended as {reading["phase"] or "(nothing)"}; nothing to publish')
            return 0
        # Only the applied revision is published. status.sync.revision(s) moves on
        # every refresh - a gitops commit whose rendered manifests are unchanged
        # leaves it ahead of the last sync forever - so gating on the two being
        # equal would drop the deployment that did happen and never recover it.

        previous = self.cursor()
        if previous.get('revision') == reading['revision']:
            self.say('already published; the cursor is current')
            return 0

        if reading['commit'] is None:
            reading['commit'] = self.newest(reading['tags'])

        finished = moment(reading['finished_at'], 'operationState.finishedAt')
        written, source = self.authored(reading['commit'])
        lead_seconds = int((finished - written).total_seconds())
        require(lead_seconds >= 0,
                f'The change is newer than the deployment that carried it ({lead_seconds} s); '
                'the image tag and the applied revision disagree')
        self.say(f'lead time {lead_seconds} s from {source} '
                 f'({written.astimezone(timezone.utc):%Y-%m-%d %H:%M} to '
                 f'{finished.astimezone(timezone.utc):%Y-%m-%d %H:%M} UTC)')

        if dry_run:
            self.say('dry run; nothing was published and the cursor is unchanged')
            return 0

        # Publish first: a crash before the cursor moves repeats a deployment on
        # the next run, which is visible. The reverse loses one silently.
        self.publish(reading, lead_seconds, finished)
        self.remember(reading)
        self.say('published one deployment and moved the cursor')
        return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description='Publish DORA deployment frequency and lead time')
    parser.add_argument('--environment', default='prod', choices=('dev', 'prod'))
    parser.add_argument('--dry-run', action='store_true', help='Measure but publish nothing')
    args = parser.parse_args(argv)
    try:
        return Dora(args.environment).run(args.dry_run)
    except DoraError as exc:
        print(f'::error::{exc}', file=sys.stderr)
        return 2


if __name__ == '__main__':
    sys.exit(main())
