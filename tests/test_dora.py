"""Offline checks for the DORA collector: no AWS, no GitHub, no Datadog."""
from datetime import datetime, timezone
import io
import json
import re
from pathlib import Path
import sys
import tempfile
import unittest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import dora  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
GITOPS = 'a1b2c3d4e5' * 4          # a plausible 40-hex gitops commit
OTHER = 'f9e8d7c6b5' * 4
COMMIT = '9249391'
STALE = 'ffffff1'                  # a tag a partial build left behind; sorts after COMMIT so order alone cannot pick it
REGISTRY = '987622176301.dkr.ecr.ap-northeast-2.amazonaws.com'
FINISHED = '2026-09-09T07:00:00Z'
WRITTEN = '2026-09-09T05:00:00Z'   # the pull request's first commit, two hours earlier
SQUASHED = '2026-09-09T06:58:00Z'  # what the squash commit itself claims
NEWER_COMMITTED = '2026-09-09T06:00:00Z'  # committer date for sha-COMMIT
OLDER_COMMITTED = '2026-09-08T06:00:00Z'  # committer date for sha-STALE
LEAD = 7200
EPOCH = int(datetime(2026, 9, 9, 7, 0, tzinfo=timezone.utc).timestamp())
IMAGES = [f'{REGISTRY}/emr/spring-boot:sha-{COMMIT}',
          f'{REGISTRY}/emr/web:sha-{COMMIT}',
          f'{REGISTRY}/emr/mirror/arangodb:3.12']


def bastion_output(applied=(f'0.3.0 {GITOPS}',), compared=(f'0.3.0 {GITOPS}',), ready=True,
                   applied_scalar='', compared_scalar='',
                   phase='Succeeded', sync='Synced', health='Healthy', finished=FINISHED,
                   images=None, absent=False):
    """Both jsonpaths print under the same prefix: the multi-source range first,
    then the single-source scalar. Exactly one of them carries a value."""
    lines = [dora.READY] if ready else []
    lines.extend([dora.ABSENT] if absent else [])
    for key, values, scalar in (('compared', compared, compared_scalar),
                                ('applied', applied, applied_scalar)):
        lines.append((f'{key} ' + ' '.join(values)).rstrip())
        lines.append(f'{key} {scalar}'.rstrip())
    lines.extend([f'phase {phase}', f'sync {sync}', f'health {health}', f'finished {finished}'])
    lines.extend(f'image {image}' for image in (IMAGES if images is None else images))
    return '\n'.join(lines) + '\n'


class FakeAws:
    """Stands in for the AWS CLI and records every call in a shared journal."""

    def __init__(self, journal, output=None, cursor=None, stderr='', overrides=None):
        self.journal = journal
        self.output = bastion_output() if output is None else output
        self.cursor = cursor
        self.stderr = stderr
        self.overrides = dict(overrides or {})

    def canned(self, service, operation):
        stored = ([{'Value': json.dumps(self.cursor)}] if self.cursor is not None else [])
        return {
            ('eks', 'list-clusters'): {'clusters': ['emr-platform-dev', 'emr-platform-prod']},
            ('eks', 'describe-cluster'): {'cluster': {'name': 'emr-platform-prod', 'status': 'ACTIVE'}},
            ('eks', 'list-access-entries'): {'accessEntries': [
                'arn:aws:iam::123456789012:role/emr-platform-prod-node',
                'arn:aws:iam::123456789012:role/emr-platform-prod-bastion']},
            ('ec2', 'describe-instances'): {'Reservations': [{'Instances': [{'InstanceId': 'i-0bastion'}]}]},
            ('ssm', 'send-command'): {'Command': {'CommandId': 'c-1'}},
            ('ssm', 'get-command-invocation'): {'Status': 'Success',
                                                'StandardOutputContent': self.output,
                                                'StandardErrorContent': self.stderr},
            ('ssm', 'get-parameters'): {'Parameters': stored, 'InvalidParameters': []},
            ('ssm', 'put-parameter'): {'Version': 1},
        }.get((service, operation), {})

    def __call__(self, argv):
        service, operation = argv[1], argv[2]
        self.journal.append(('aws', service, operation, argv))
        return json.dumps(self.overrides.get((service, operation), self.canned(service, operation)))

    def calls(self, service, operation):
        return [entry[3] for entry in self.journal
                if entry[0] == 'aws' and entry[1:3] == (service, operation)]


class FakeHttp:
    """Stands in for GitHub and Datadog. Answers 200/202 unless told otherwise."""

    def __init__(self, journal, written=WRITTEN, squashed=SQUASHED, pulls=None, answers=None, commits=None):
        self.journal = journal
        self.written = written
        self.squashed = squashed
        self.pulls = [{'number': 7, 'merged_at': '2026-09-09T06:58:00Z'}] if pulls is None else pulls
        self.answers = dict(answers or {})
        # sha -> committer date, for the newest() lookup on a bare commit sha.
        # Keyed separately from `answers` because that matches by substring and
        # a sha is also a substring of its own .../pulls URL.
        self.commits = dict(commits or {})

    def __call__(self, method, url, headers, body=None):
        self.journal.append(('http', method, url, body, headers))
        for fragment, answer in self.answers.items():
            if fragment in url:
                return answer
        if url.endswith('/pulls'):
            return 200, json.dumps(self.pulls)
        if '/pulls/' in url and url.endswith('/commits?per_page=100'):
            return 200, json.dumps([{'commit': {'author': {'date': self.written}}},
                                    {'commit': {'author': {'date': '2026-09-09T05:30:00Z'}}}])
        if '/commits/' in url and not url.endswith('/pulls'):
            sha = url.rsplit('/', 1)[-1]
            if sha in self.commits:
                return 200, json.dumps({'commit': {'committer': {'date': self.commits[sha]}}})
            return 200, json.dumps({'commit': {'author': {'date': self.squashed}}})
        return 202, '{}'

    def posts(self, fragment):
        return [entry for entry in self.journal
                if entry[0] == 'http' and entry[1] == 'POST' and fragment in entry[2]]

    def gets(self):
        return [entry for entry in self.journal if entry[0] == 'http' and entry[1] == 'GET']

    def series(self, name):
        body = self.posts('/api/v1/series')[0][3]
        return next(entry for entry in body['series'] if entry['metric'] == name)


class Harness:
    """A throwaway repository root holding only the environment file dora reads."""

    def __init__(self, config=None):
        self.folder = tempfile.TemporaryDirectory()
        self.root = Path(self.folder.name)
        (self.root / 'deployment').mkdir()
        document = {'environment': 'prod', 'region': 'ap-northeast-2',
                    'cluster_name': 'emr-platform-prod', 'project_name': 'emr-platform'}
        document.update(config or {})
        (self.root / 'deployment/prod.json').write_text(json.dumps(document), encoding='utf-8')
        self.journal = []

    def collector(self, aws=None, http=None, environ=None, now=EPOCH + 120):
        self.aws = aws or FakeAws(self.journal)
        self.http = http or FakeHttp(self.journal)
        return dora.Dora(root=self.root, command=self.aws, http=self.http,
                         sleep=lambda _seconds: None, clock=lambda: now, out=io.StringIO(),
                         environ={'DD_API_KEY': 'dd-secret', 'DORA_GITHUB_TOKEN': 'gh-secret',
                                  **(environ or {})})

    def close(self):
        self.folder.cleanup()


class Base(unittest.TestCase):
    def setUp(self):
        self.harness = Harness()
        self.addCleanup(self.harness.close)


class ReadingTests(Base):
    def read(self, **changes):
        return self.harness.collector().reading(bastion_output(**changes))

    def test_the_gitops_commit_is_picked_out_of_a_multi_source_revision_list(self):
        # revisions[] carries the chart version beside the git sha; only one is a commit.
        self.assertEqual(self.read()['revision'], GITOPS)

    def test_a_single_source_application_falls_back_to_the_scalar_revision(self):
        # A single-source Application leaves revisions[] empty and fills revision.
        reading = self.read(applied=(), compared=(),
                            applied_scalar=GITOPS, compared_scalar=GITOPS)
        self.assertEqual((reading['revision'], reading['compared']), (GITOPS, GITOPS))

    def test_the_applied_and_compared_revisions_are_kept_apart(self):
        reading = self.read(applied=(f'0.3.0 {GITOPS}',), compared=(f'0.3.0 {OTHER}',))
        self.assertEqual((reading['revision'], reading['compared']), (GITOPS, OTHER))

    def test_two_different_applied_commits_are_refused(self):
        with self.assertRaises(dora.DoraError) as caught:
            self.read(applied=(f'0.3.0 {GITOPS} {OTHER}',))
        self.assertIn('applied gitops commit', str(caught.exception))

    def test_an_application_that_was_never_synced_says_so(self):
        with self.assertRaises(dora.DoraError) as caught:
            self.read(applied=('0.3.0',))
        self.assertIn('never have been synced', str(caught.exception))

    def test_output_without_the_ready_marker_blames_the_kubeconfig_step(self):
        with self.assertRaises(dora.DoraError) as caught:
            self.read(ready=False)
        self.assertIn('never reached kubectl', str(caught.exception))

    def test_the_remote_error_is_carried_into_the_message(self):
        collector = self.harness.collector()
        with self.assertRaises(dora.DoraError) as caught:
            collector.reading(bastion_output(ready=False), 'error: applications.argoproj.io is forbidden')
        self.assertIn('forbidden', str(caught.exception))

    def test_mirrored_images_without_an_app_tag_are_ignored(self):
        self.assertEqual(self.read()['commit'], COMMIT)

    def test_several_app_tags_are_kept_not_refused(self):
        # A partial build leaves more than one tag behind; that is not a
        # half-finished rollout, so reading() must not refuse it.
        images = [f'{REGISTRY}/emr/spring-boot:sha-{COMMIT}', f'{REGISTRY}/emr/web:sha-0000001']
        reading = self.read(images=images)
        self.assertEqual(reading['tags'], sorted([COMMIT, '0000001']))
        self.assertIsNone(reading['commit'])

    def test_a_namespace_with_no_app_image_is_refused(self):
        with self.assertRaises(dora.DoraError):
            self.read(images=[f'{REGISTRY}/emr/mirror/arangodb:3.12'])

    def test_the_state_words_survive(self):
        reading = self.read(phase='Failed', sync='OutOfSync', health='Degraded')
        self.assertEqual((reading['phase'], reading['sync'], reading['health']),
                         ('Failed', 'OutOfSync', 'Degraded'))

    def test_the_absent_marker_wins_over_every_other_check(self):
        # Without it the empty fields would be refused as a sync that never happened.
        self.assertIn('has not been created yet', self.read(absent=True, applied=(), compared=(), images=[]))
        # Even ahead of the READY check: the marker is the more specific explanation.
        self.assertIn('has not been created yet', self.read(absent=True, ready=False))

    def test_the_remote_script_marks_a_missing_application_right_after_ready(self):
        script = dora.REMOTE.substitute(region='ap-northeast-2', cluster='emr-platform-prod',
                                        ready=dora.READY, absent=dora.ABSENT,
                                        application='bitcomputer', namespace='bitcomputer').splitlines()
        marker = script[script.index(f'echo {dora.READY}') + 1]
        self.assertIn('kubectl -n argocd get application bitcomputer -o name', marker)
        self.assertTrue(marker.endswith(f'|| echo {dora.ABSENT}'), marker)


class MixedTagTests(Base):
    """A partial build leaves more than one image tag behind; newest() picks
    which of them is this deployment."""

    def test_the_newest_tag_by_committer_date_is_chosen(self):
        http = FakeHttp(self.harness.journal, commits={COMMIT: NEWER_COMMITTED, STALE: OLDER_COMMITTED})
        collector = self.harness.collector(http=http)
        self.assertEqual(collector.newest([COMMIT, STALE]), COMMIT)

    def test_a_tie_in_committer_date_is_refused(self):
        http = FakeHttp(self.harness.journal, commits={COMMIT: NEWER_COMMITTED, STALE: NEWER_COMMITTED})
        collector = self.harness.collector(http=http)
        with self.assertRaises(dora.DoraError) as caught:
            collector.newest([COMMIT, STALE])
        self.assertIn('share a committer date', str(caught.exception))

    def test_a_broken_commit_lookup_is_refused(self):
        http = FakeHttp(self.harness.journal, answers={'/commits/': (404, '{}')})
        collector = self.harness.collector(http=http)
        with self.assertRaises(dora.DoraError) as caught:
            collector.newest([COMMIT, STALE])
        self.assertIn('GitHub answered 404', str(caught.exception))

    def test_a_commit_body_without_a_committer_date_is_refused(self):
        http = FakeHttp(self.harness.journal, answers={'/commits/': (200, '{}')})
        collector = self.harness.collector(http=http)
        with self.assertRaises(dora.DoraError) as caught:
            collector.newest([COMMIT, STALE])
        self.assertIn('unexpected commit body', str(caught.exception))

    def test_an_already_published_revision_does_not_call_github_for_newest(self):
        # The cursor already carries this revision, so run() returns before it
        # would ever need to decide which of several tags is the newest.
        images = [f'{REGISTRY}/emr/spring-boot:sha-{COMMIT}', f'{REGISTRY}/emr/web:sha-{STALE}']
        aws = FakeAws(self.harness.journal, output=bastion_output(images=images),
                      cursor={'revision': GITOPS, 'commit': COMMIT})
        http = FakeHttp(self.harness.journal, commits={COMMIT: NEWER_COMMITTED, STALE: OLDER_COMMITTED})
        collector = self.harness.collector(aws=aws, http=http)
        self.assertEqual(collector.run(), 0)
        self.assertIn('already published', collector.out.getvalue())
        self.assertEqual(http.gets(), [])

    def test_the_published_event_uses_the_newest_tag(self):
        images = [f'{REGISTRY}/emr/spring-boot:sha-{COMMIT}', f'{REGISTRY}/emr/web:sha-{STALE}']
        aws = FakeAws(self.harness.journal, output=bastion_output(images=images))
        http = FakeHttp(self.harness.journal, commits={COMMIT: NEWER_COMMITTED, STALE: OLDER_COMMITTED})
        collector = self.harness.collector(aws=aws, http=http)
        self.assertEqual(collector.run(), 0)
        event = http.posts('/api/v1/events')[0][3]
        self.assertEqual(event['title'], f'deploy prod sha-{COMMIT}')
        self.assertIn(f'sha:{COMMIT}', event['tags'])
        self.assertNotIn(f'sha:{STALE}', event['tags'])
        stored = json.loads(aws.calls('ssm', 'put-parameter')[0][-1])
        self.assertEqual(stored['commit'], COMMIT)


class TornDownTests(Base):
    """prod is torn down between builds; the 30-minute schedule must not fail then."""

    def test_a_missing_cluster_is_skipped_without_touching_anything(self):
        aws = FakeAws(self.harness.journal, overrides={('eks', 'list-clusters'): {'clusters': ['emr-platform-dev']}})
        collector = self.harness.collector(aws=aws)
        self.assertEqual(collector.run(), 0)
        self.assertIn('torn down', collector.out.getvalue())
        self.assertEqual([entry[1:3] for entry in self.harness.journal], [('eks', 'list-clusters')])

    def test_a_standing_cluster_without_a_bastion_still_fails(self):
        # ACTIVE and the access entry granted: past the build window, so this is a fault.
        aws = FakeAws(self.harness.journal, overrides={('ec2', 'describe-instances'): {'Reservations': []}})
        with self.assertRaises(dora.DoraError) as caught:
            self.harness.collector(aws=aws).run()
        self.assertIn('found 0', str(caught.exception))
        self.assertEqual(len(aws.calls('eks', 'describe-cluster')), 1)
        self.assertEqual(len(aws.calls('eks', 'list-access-entries')), 1)

    def test_a_cluster_with_a_similar_name_does_not_count(self):
        aws = FakeAws(self.harness.journal,
                      overrides={('eks', 'list-clusters'): {'clusters': ['emr-platform-prod-old']}})
        self.assertEqual(self.harness.collector(aws=aws).run(), 0)
        self.assertEqual(aws.calls('ec2', 'describe-instances'), [])

    def test_a_cluster_that_is_not_active_is_skipped_without_touching_the_bastion(self):
        # CREATING during a build, DELETING during a teardown: the cluster is
        # listed but nothing on it can be read yet.
        for status in ('CREATING', 'DELETING'):
            harness = Harness()
            self.addCleanup(harness.close)
            aws = FakeAws(harness.journal, overrides={('eks', 'describe-cluster'): {
                'cluster': {'name': 'emr-platform-prod', 'status': status}}})
            collector = harness.collector(aws=aws)
            self.assertEqual(collector.run(), 0)
            self.assertIn(status, collector.out.getvalue())
            self.assertEqual([entry[1:3] for entry in harness.journal],
                             [('eks', 'list-clusters'), ('eks', 'describe-cluster')])
            self.assertIn('emr-platform-prod', aws.calls('eks', 'describe-cluster')[0])

    def test_an_updating_cluster_is_still_observed(self):
        aws = FakeAws(self.harness.journal, overrides={('eks', 'describe-cluster'): {
            'cluster': {'name': 'emr-platform-prod', 'status': 'UPDATING'}}})
        collector = self.harness.collector(aws=aws)
        self.assertEqual(collector.run(), 0)
        self.assertEqual(len(aws.calls('ssm', 'send-command')), 1)
        self.assertIn('observed', collector.out.getvalue())

    def test_a_failed_or_unknown_cluster_status_is_a_fault(self):
        for status in ('FAILED', ''):
            harness = Harness()
            self.addCleanup(harness.close)
            aws = FakeAws(harness.journal, overrides={('eks', 'describe-cluster'): {
                'cluster': {'name': 'emr-platform-prod', 'status': status}}})
            with self.assertRaises(dora.DoraError) as caught:
                harness.collector(aws=aws).run()
            self.assertIn(status or '(no status)', str(caught.exception))
            self.assertEqual(aws.calls('ssm', 'send-command'), [])

    def test_an_application_before_its_first_sync_is_skipped(self):
        output = bastion_output(applied=(), phase='', sync='OutOfSync', health='Missing', finished='')
        aws = FakeAws(self.harness.journal, output=output)
        collector = self.harness.collector(aws=aws)
        self.assertEqual(collector.run(), 0)
        self.assertIn('has not finished its first sync yet', collector.out.getvalue())
        self.assertEqual(self.harness.http.posts('datadoghq.com'), [])
        self.assertEqual(aws.calls('ssm', 'put-parameter'), [])

    def test_a_cluster_without_the_bastion_access_entry_is_skipped(self):
        # enable_bastion_cluster_access comes after the cluster in a build and
        # before it in a teardown. The node role and another environment's
        # Bastion do not count, nor does a role whose name only starts the same.
        aws = FakeAws(self.harness.journal, overrides={('eks', 'list-access-entries'): {'accessEntries': [
            'arn:aws:iam::123456789012:role/emr-platform-prod-node',
            'arn:aws:iam::123456789012:role/emr-platform-dev-bastion',
            'arn:aws:iam::123456789012:role/emr-platform-prod-bastion-old']}})
        collector = self.harness.collector(aws=aws)
        self.assertEqual(collector.run(), 0)
        self.assertIn('not granted yet', collector.out.getvalue())
        self.assertIn('emr-platform-prod', aws.calls('eks', 'list-access-entries')[0])
        self.assertEqual(aws.calls('ec2', 'describe-instances'), [])
        self.assertEqual([entry for entry in self.harness.journal if entry[1] == 'ssm'], [])

    def test_an_application_that_does_not_exist_yet_is_skipped(self):
        # Access granted, Argo CD not bootstrapped: every field is empty and the
        # namespace holds no deployment, which must not read as a failed sync.
        output = bastion_output(absent=True, applied=(), compared=(), phase='', sync='', health='',
                                finished='', images=[])
        aws = FakeAws(self.harness.journal, output=output)
        collector = self.harness.collector(aws=aws)
        self.assertEqual(collector.run(), 0)
        self.assertIn('has not been created yet', collector.out.getvalue())
        self.assertEqual(self.harness.http.posts('datadoghq.com'), [])
        self.assertEqual(self.harness.http.gets(), [])
        self.assertEqual(aws.calls('ssm', 'put-parameter'), [])


class GateTests(Base):
    """Everything that must stop before a deployment is counted."""

    def published(self, **changes):
        aws = FakeAws(self.harness.journal, output=bastion_output(**changes))
        collector = self.harness.collector(aws=aws)
        self.assertEqual(collector.run(), 0)
        return self.harness.http.posts('/api/v1/events'), aws

    def test_an_unhealthy_application_publishes_nothing(self):
        # A failed sync belongs to change failure rate, which this does not measure.
        events, aws = self.published(health='Degraded')
        self.assertEqual(events, [])
        self.assertEqual(aws.calls('ssm', 'put-parameter'), [])

    def test_an_out_of_sync_application_publishes_nothing(self):
        events, aws = self.published(sync='OutOfSync')
        self.assertEqual(events, [])

    def test_a_sync_that_did_not_succeed_publishes_nothing(self):
        events, _ = self.published(phase='Error')
        self.assertEqual(events, [])

    def test_a_comparison_that_moved_past_the_last_sync_still_publishes_it(self):
        # A gitops commit whose rendered manifests are unchanged moves the
        # comparison revision without any sync, and it never moves back. Refusing
        # to publish while the two disagree would lose the deployment that did
        # happen for good. Only the applied revision is ever published, so the
        # commit the comparison points at cannot be counted by mistake.
        events, aws = self.published(compared=(f'0.3.0 {OTHER}',))
        self.assertEqual(len(events), 1)
        self.assertIn(GITOPS, json.dumps(events[0][3]))
        self.assertNotIn(OTHER, json.dumps(events[0][3]))
        stored = json.loads(aws.calls('ssm', 'put-parameter')[0][-1])
        self.assertEqual(stored['revision'], GITOPS)

    def test_the_same_revision_is_never_published_twice(self):
        aws = FakeAws(self.harness.journal, cursor={'revision': GITOPS, 'commit': COMMIT})
        collector = self.harness.collector(aws=aws)
        self.assertEqual(collector.run(), 0)
        self.assertEqual(self.harness.http.posts('/api/v1/events'), [])
        self.assertEqual(aws.calls('ssm', 'put-parameter'), [])

    def test_a_different_revision_after_a_cursor_is_published(self):
        aws = FakeAws(self.harness.journal, cursor={'revision': OTHER, 'commit': '0000001'})
        self.harness.collector(aws=aws).run()
        self.assertEqual(len(self.harness.http.posts('/api/v1/events')), 1)


class PublishTests(Base):
    def test_a_new_deployment_is_published_and_the_cursor_moves(self):
        collector = self.harness.collector()
        self.assertEqual(collector.run(), 0)
        self.assertEqual(len(self.harness.http.posts('/api/v1/events')), 1)
        self.assertEqual(len(self.harness.http.posts('/api/v1/series')), 1)
        self.assertEqual(len(self.harness.aws.calls('ssm', 'put-parameter')), 1)

    def test_publication_happens_before_the_cursor_moves(self):
        # The reverse order loses a deployment silently when publishing fails.
        self.harness.collector().run()
        kinds = [entry[0] if entry[0] == 'http' else entry[2] for entry in self.harness.journal]
        self.assertLess(kinds.index('http'), kinds.index('put-parameter'))

    def test_the_deployment_count_is_one_per_deployment(self):
        # A copy-paste that put lead_seconds in this point would inflate the
        # deployment frequency by three orders of magnitude and look plausible.
        self.harness.collector().run()
        count = self.harness.http.series('emr.deploy.count')
        self.assertEqual(count['type'], 'count')
        self.assertEqual(count['points'], [[EPOCH, 1]])

    def test_the_lead_time_point_carries_the_measured_seconds(self):
        self.harness.collector().run()
        lead = self.harness.http.series('emr.deploy.lead_time_seconds')
        self.assertEqual(lead['type'], 'gauge')
        self.assertEqual(lead['points'], [[EPOCH, LEAD]])

    def test_every_timestamp_is_the_moment_the_sync_finished(self):
        # Not merely equal to each other: pinned to finishedAt, so a refactor to
        # collection time cannot pass.
        self.harness.collector().run()
        event = self.harness.http.posts('/api/v1/events')[0][3]
        self.assertEqual(event['date_happened'], EPOCH)
        for name in ('emr.deploy.count', 'emr.deploy.lead_time_seconds'):
            self.assertEqual(self.harness.http.series(name)['points'][0][0], EPOCH)

    def test_the_commit_and_the_revision_are_both_tagged(self):
        self.harness.collector().run()
        tags = self.harness.http.posts('/api/v1/events')[0][3]['tags']
        self.assertIn(f'sha:{COMMIT}', tags)
        self.assertIn(f'revision:{GITOPS}', tags)

    def test_a_dry_run_measures_but_changes_nothing(self):
        collector = self.harness.collector()
        self.assertEqual(collector.run(dry_run=True), 0)
        self.assertEqual([entry for entry in self.harness.journal
                          if entry[0] == 'http' and entry[1] == 'POST'], [])
        self.assertEqual(self.harness.aws.calls('ssm', 'put-parameter'), [])


class IngestionWindowTests(Base):
    """Datadog drops series points older than an hour and still answers 202."""

    def test_a_late_run_keeps_the_deployment_and_says_the_point_moved(self):
        collector = self.harness.collector(now=EPOCH + 7200)
        collector.run()
        for name in ('emr.deploy.count', 'emr.deploy.lead_time_seconds'):
            entry = self.harness.http.series(name)
            self.assertEqual(entry['points'][0][0], EPOCH + 7200)
            self.assertIn('late:true', entry['tags'])

    def test_a_late_run_still_dates_the_event_when_it_happened(self):
        collector = self.harness.collector(now=EPOCH + 7200)
        collector.run()
        self.assertEqual(self.harness.http.posts('/api/v1/events')[0][3]['date_happened'], EPOCH)

    def test_the_lead_time_value_does_not_change_when_the_point_moves(self):
        collector = self.harness.collector(now=EPOCH + 7200)
        collector.run()
        self.assertEqual(self.harness.http.series('emr.deploy.lead_time_seconds')['points'][0][1], LEAD)

    def test_a_run_inside_the_window_is_not_marked_late(self):
        self.harness.collector(now=EPOCH + dora.LATE_AFTER).run()
        self.assertNotIn('late:true', self.harness.http.series('emr.deploy.count')['tags'])

    def test_a_deployment_from_the_future_is_refused(self):
        collector = self.harness.collector(now=EPOCH - 3600)
        with self.assertRaises(dora.DoraError) as caught:
            collector.run()
        self.assertIn('in the future', str(caught.exception))


class LeadTimeTests(Base):
    def test_the_clock_starts_at_the_first_commit_of_the_pull_request(self):
        # A squash merge rewrites the merged commit's author date to the merge
        # time; using it would report four minutes for three days of work.
        self.harness.collector().run()
        self.assertEqual(self.harness.http.series('emr.deploy.lead_time_seconds')['points'][0][1], LEAD)

    def test_a_direct_push_falls_back_to_the_commit_itself(self):
        http = FakeHttp(self.harness.journal, pulls=[])
        self.harness.collector(http=http).run()
        self.assertEqual(http.series('emr.deploy.lead_time_seconds')['points'][0][1], 120)

    def test_an_unmerged_pull_request_is_not_preferred_over_a_merged_one(self):
        http = FakeHttp(self.harness.journal,
                        pulls=[{'number': 9, 'merged_at': None}, {'number': 7, 'merged_at': FINISHED}])
        self.harness.collector(http=http).run()
        asked = [entry[2] for entry in http.gets() if '/pulls/' in entry[2]]
        self.assertTrue(any('/pulls/7/commits' in url for url in asked), asked)

    def test_a_missing_pull_requests_permission_falls_back_to_the_commit(self):
        # The App may hold Contents: read alone. The pull request endpoints answer
        # 403 there (404 on a private repository); losing the precise start of the
        # clock must not lose the deployment.
        for status in (403, 404):
            http = FakeHttp(self.harness.journal, answers={'/pulls': (status, '{}')})
            harness = Harness()
            collector = dora.Dora(root=harness.root, command=FakeAws(harness.journal), http=http,
                                  sleep=lambda _seconds: None, clock=lambda: EPOCH + 120,
                                  out=io.StringIO(),
                                  environ={'DD_API_KEY': 'dd-secret', 'DORA_GITHUB_TOKEN': 'gh-secret'})
            self.assertEqual(collector.run(), 0)
            self.assertEqual(http.series('emr.deploy.lead_time_seconds')['points'][0][1], 120)
            harness.close()

    def test_a_change_newer_than_its_deployment_is_refused(self):
        # The image tag and the applied revision disagree; the number would be negative.
        http = FakeHttp(self.harness.journal, written='2026-09-09T09:00:00Z')
        with self.assertRaises(dora.DoraError) as caught:
            self.harness.collector(http=http).run()
        self.assertIn('newer than the deployment', str(caught.exception))


class FailureTests(Base):
    def test_a_github_error_stops_the_run_without_moving_the_cursor(self):
        http = FakeHttp(self.harness.journal, answers={'api.github.com': (404, '{}')})
        with self.assertRaises(dora.DoraError) as caught:
            self.harness.collector(http=http).run()
        self.assertIn('GitHub answered 404', str(caught.exception))
        self.assertEqual(self.harness.aws.calls('ssm', 'put-parameter'), [])

    def test_a_datadog_error_stops_the_run_without_moving_the_cursor(self):
        http = FakeHttp(self.harness.journal, answers={'/api/v1/events': (403, 'forbidden')})
        with self.assertRaises(dora.DoraError) as caught:
            self.harness.collector(http=http).run()
        self.assertIn('Datadog answered 403', str(caught.exception))
        self.assertEqual(self.harness.aws.calls('ssm', 'put-parameter'), [])

    def test_a_missing_datadog_key_is_named(self):
        collector = self.harness.collector(environ={'DD_API_KEY': ''})
        with self.assertRaises(dora.DoraError) as caught:
            collector.run()
        self.assertIn('DD_API_KEY', str(caught.exception))

    def test_a_missing_github_token_is_named(self):
        collector = self.harness.collector(environ={'DORA_GITHUB_TOKEN': ''})
        with self.assertRaises(dora.DoraError) as caught:
            collector.run()
        self.assertIn('DORA_GITHUB_TOKEN', str(caught.exception))

    def test_a_missing_finish_time_is_refused(self):
        aws = FakeAws(self.harness.journal, output=bastion_output(finished=''))
        with self.assertRaises(dora.DoraError) as caught:
            self.harness.collector(aws=aws).run()
        self.assertIn('finishedAt', str(caught.exception))

    def test_a_failed_bastion_command_reports_the_remote_error(self):
        aws = FakeAws(self.harness.journal, stderr='update-kubeconfig failed for emr-platform-prod',
                      overrides={('ssm', 'get-command-invocation'):
                                 {'Status': 'Failed',
                                  'StandardErrorContent': 'update-kubeconfig failed for emr-platform-prod'}})
        with self.assertRaises(dora.DoraError) as caught:
            self.harness.collector(aws=aws).run()
        self.assertIn('update-kubeconfig failed', str(caught.exception))

    def test_an_ambiguous_bastion_is_refused(self):
        aws = FakeAws(self.harness.journal, overrides={('ec2', 'describe-instances'): {
            'Reservations': [{'Instances': [{'InstanceId': 'i-a'}, {'InstanceId': 'i-b'}]}]}})
        with self.assertRaises(dora.DoraError):
            self.harness.collector(aws=aws).run()

    def test_a_corrupt_cursor_is_reported_rather_than_ignored(self):
        aws = FakeAws(self.harness.journal)
        aws.overrides[('ssm', 'get-parameters')] = {'Parameters': [{'Value': 'not json'}]}
        with self.assertRaises(dora.DoraError) as caught:
            self.harness.collector(aws=aws).run()
        self.assertIn('cursor', str(caught.exception))


class SiteTests(Base):
    def test_the_default_site_is_the_united_states(self):
        self.harness.collector().run()
        self.assertTrue(self.harness.http.posts('/api/v1/events')[0][2]
                        .startswith('https://api.datadoghq.com/'))

    def test_the_site_is_switchable_without_touching_the_code(self):
        self.harness.collector(environ={'DD_SITE': 'ap1.datadoghq.com'}).run()
        self.assertTrue(self.harness.http.posts('/api/v1/events')[0][2]
                        .startswith('https://api.ap1.datadoghq.com/'))

    def test_a_malformed_site_is_refused_before_any_request(self):
        collector = self.harness.collector(environ={'DD_SITE': 'https://evil.example.com/x'})
        with self.assertRaises(dora.DoraError) as caught:
            collector.run()
        self.assertIn('DD_SITE', str(caught.exception))


class CredentialTests(Base):
    """Each credential must reach exactly one host and nothing else."""

    def requests(self):
        self.harness.collector().run()
        return [entry for entry in self.harness.journal if entry[0] == 'http']

    def test_the_github_token_never_reaches_datadog(self):
        for _method, url, _body, headers in ((entry[1], entry[2], entry[3], entry[4])
                                             for entry in self.requests()):
            if 'datadoghq.com' in url:
                self.assertNotIn('Authorization', headers)
                self.assertNotIn('gh-secret', json.dumps(headers))

    def test_the_datadog_key_never_reaches_github(self):
        for entry in self.requests():
            url, headers = entry[2], entry[4]
            if 'api.github.com' in url:
                self.assertNotIn('DD-API-KEY', headers)
                self.assertNotIn('dd-secret', json.dumps(headers))

    def test_each_host_still_receives_the_credential_it_needs(self):
        seen = {'datadog': False, 'github': False}
        for entry in self.requests():
            url, headers = entry[2], entry[4]
            if 'datadoghq.com' in url:
                seen['datadog'] = headers.get('DD-API-KEY') == 'dd-secret'
            if 'api.github.com' in url:
                seen['github'] = headers.get('Authorization') == 'Bearer gh-secret'
        self.assertEqual(seen, {'datadog': True, 'github': True})

    def test_no_secret_is_written_to_the_cursor(self):
        self.harness.collector().run()
        parameters = json.dumps(self.harness.aws.calls('ssm', 'put-parameter'))
        for secret in ('dd-secret', 'gh-secret'):
            self.assertNotIn(secret, parameters)


class WorkflowTests(unittest.TestCase):
    def workflow(self):
        return yaml.load((ROOT / '.github/workflows/infra.yml').read_text(encoding='utf-8'),
                         Loader=yaml.BaseLoader)

    def test_dora_is_a_dispatch_operation(self):
        options = self.workflow()['on']['workflow_dispatch']['inputs']['operation']['options']
        self.assertIn('dora', options)

    def workflow_text(self):
        return (ROOT / '.github/workflows/infra.yml').read_text(encoding='utf-8')

    def scheduled_crons(self):
        """Live cron expressions, or the commented-out ones while the schedule is paused.

        The schedule fires from the default branch, and the new account's trust
        policy admits release alone, so the trigger is paused as a comment until the
        two agree again (2026-10-01). The cadence contract below must hold for the
        expression that will be revived, not only for a live one.
        """
        schedule = self.workflow()['on'].get('schedule')
        if schedule:
            return [entry['cron'] for entry in schedule]
        return re.findall(r"^\s*#\s+- cron: '([^']+)'", self.workflow_text(), re.MULTILINE)

    def test_the_collector_is_scheduled_or_paused_with_a_documented_reason(self):
        if 'schedule' in self.workflow()['on']:
            return
        text = self.workflow_text()
        self.assertRegex(text, r"\n\s*# schedule:\s*\n", 'paused trigger must stay in the file as a comment')
        # Whoever revives it has to fix the branch/trust mismatch first; say so next to it.
        self.assertIn('신뢰 정책', text)

    def test_the_schedule_is_inside_the_datadog_ingestion_window(self):
        # A slower cadence would push every point past the one-hour limit and
        # every deployment would arrive tagged late.
        expressions = self.scheduled_crons()
        self.assertTrue(expressions, 'no cron expression, live or paused, in infra.yml')
        self.assertTrue(any(entry.startswith('*/') and int(entry.split()[0][2:]) <= 30
                            for entry in expressions), expressions)

    def test_the_job_never_runs_terraform_or_asks_for_approval(self):
        body = yaml.dump(self.workflow()['jobs']['dora'])
        self.assertIn('dora.py', body)
        self.assertNotIn('deploy.py', body)
        self.assertNotIn('terraform', body)
        for name in ('deploy', 'approval'):
            self.assertNotIn("'dora'", self.workflow()['jobs'][name]['if'])

    def test_the_job_holds_no_write_permission_on_the_repository(self):
        permissions = self.workflow()['jobs']['dora']['permissions']
        self.assertEqual(permissions.get('contents'), 'read')
        self.assertEqual(permissions.get('id-token'), 'write')

    def test_the_credentials_come_from_the_github_app_and_a_secret(self):
        body = yaml.dump(self.workflow()['jobs']['dora'])
        self.assertIn('DORA_APP_ID', body)
        self.assertIn('DORA_APP_PRIVATE_KEY', body)
        self.assertIn('DD_API_KEY', body)


if __name__ == '__main__':
    unittest.main()
