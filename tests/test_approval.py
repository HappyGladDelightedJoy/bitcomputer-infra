"""Offline checks for the apply approval gate and its workflow wiring."""
import io
from pathlib import Path
import sys
import unittest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import approval  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
ENV = {
    'GITHUB_REPOSITORY': 'HappyGladDelightedJoy/bitcomputer-infra',
    'GITHUB_SHA': 'a' * 40,
    'GITHUB_RUN_ID': '99',
    'GITHUB_ACTOR': 'requester',
    'GITHUB_SERVER_URL': 'https://github.com',
    'DEPLOY_APPROVERS': 'requester, reviewer',
    'APPROVAL_POLL_SECONDS': '1',
}


class FakeClient:
    """Records writes and replays a scripted comment timeline."""

    def __init__(self, timeline=(), permissions=None):
        self.timeline = list(timeline)
        self.permissions = permissions or {}
        self.writes = []
        self.state = None

    def request(self, method, path, payload=None):
        if method == 'GET' and path.startswith('collaborators/'):
            level = self.permissions.get(path.split('/')[1])
            if level == 'error':
                raise approval.ApprovalError('GitHub API GET collaborators failed with 403')
            return {'permission': level}
        self.writes.append((method, path, payload))
        if method == 'POST' and path == 'issues':
            return {'number': 7}
        if method == 'GET' and path.startswith('issues/7/comments'):
            return self.timeline.pop(0) if self.timeline else []
        if method == 'PATCH' and path == 'issues/7':
            self.state = payload['state']
            return {}
        return {}


def comment(login, body):
    return {'user': {'login': login}, 'body': body}


def gate(client, ticks=(), **overrides):
    clock = iter(list(ticks) + [10 ** 6])
    return approval.Gate(client, env=dict(ENV, **overrides), sleep=lambda _: None,
                         now=lambda: next(clock), out=io.StringIO())


class ApproverListTests(unittest.TestCase):
    def test_requester_alone_cannot_form_a_two_person_rule(self):
        with self.assertRaises(approval.ApprovalError):
            gate(FakeClient(), DEPLOY_APPROVERS='requester').approvers()

    def test_empty_list_is_rejected(self):
        with self.assertRaises(approval.ApprovalError):
            gate(FakeClient(), DEPLOY_APPROVERS='').approvers()

    def test_invalid_login_is_rejected(self):
        with self.assertRaises(approval.ApprovalError):
            gate(FakeClient(), DEPLOY_APPROVERS='reviewer, not a login').approvers()

    def test_requester_is_dropped_from_the_deciding_set(self):
        names, actor, others = gate(FakeClient()).approvers()
        self.assertEqual(names, ['requester', 'reviewer'])
        self.assertEqual((actor, others), ('requester', ['reviewer']))

    def test_check_rejects_a_non_numeric_plan_run(self):
        with self.assertRaises(approval.ApprovalError):
            gate(FakeClient()).check('prod', 'abc', '1')

    def test_check_rejects_an_unknown_environment(self):
        with self.assertRaises(approval.ApprovalError):
            gate(FakeClient()).check('staging', '5', '1')

    def test_check_rejects_an_out_of_range_timeout(self):
        with self.assertRaises(approval.ApprovalError):
            gate(FakeClient(), APPROVAL_TIMEOUT_MINUTES='0').check('prod', '5', '1')


class DecisionTests(unittest.TestCase):
    def test_approval_by_another_person_releases_the_apply(self):
        client = FakeClient([[comment('reviewer', 'approve')]])
        self.assertEqual(gate(client, ticks=[0, 1]).run('prod', '5', '1'), 0)
        self.assertEqual(client.state, 'closed')
        self.assertIn('Approved by @reviewer', client.writes[-2][2]['body'])

    def test_self_approval_never_counts(self):
        client = FakeClient([[comment('requester', 'approve')], [comment('requester', 'approve')]])
        with self.assertRaises(approval.ApprovalError):
            gate(client, ticks=[0, 10 ** 6]).run('prod', '5', '1')
        self.assertEqual(client.state, 'closed')

    def test_a_stranger_cannot_approve(self):
        client = FakeClient([[comment('outsider', 'approve')]])
        with self.assertRaises(approval.ApprovalError):
            gate(client, ticks=[0, 10 ** 6]).run('prod', '5', '1')

    def test_denial_stops_the_apply(self):
        client = FakeClient([[comment('reviewer', 'deny')]])
        with self.assertRaises(approval.ApprovalError):
            gate(client, ticks=[0, 1]).run('prod', '5', '1')
        self.assertIn('Denied by @reviewer', client.writes[-2][2]['body'])

    def test_unrelated_chatter_is_ignored_until_the_decision(self):
        client = FakeClient([[comment('reviewer', 'looking at it')],
                             [comment('reviewer', 'looking at it'), comment('reviewer', 'APPROVE')]])
        self.assertEqual(gate(client, ticks=[0, 1, 2]).run('prod', '5', '1'), 0)

    def test_timeout_closes_the_issue_and_fails(self):
        client = FakeClient([[]])
        with self.assertRaises(approval.ApprovalError):
            gate(client, ticks=[0, 10 ** 6]).run('prod', '5', '1')
        self.assertIn('No decision', client.writes[-2][2]['body'])
        self.assertEqual(client.state, 'closed')

    def test_issue_body_links_the_saved_plan_and_names_the_approvers(self):
        client = FakeClient([[comment('reviewer', 'approve')]])
        gate(client, ticks=[0, 1]).run('prod', '5', '2')
        body = client.writes[0][2]['body']
        self.assertIn('actions/runs/5/attempts/2', body)
        self.assertIn('@reviewer', body)
        self.assertNotIn('@requester', body)

    def test_no_cloud_credential_is_read(self):
        client = FakeClient([[comment('reviewer', 'approve')]])
        env = dict(ENV, AWS_ROLE_ARN='arn:aws:iam::1:role/x', TF_STATE_BUCKET='b')
        instance = approval.Gate(client, env=env, sleep=lambda _: None,
                                 now=iter([0, 1, 10 ** 6]).__next__, out=io.StringIO())
        instance.run('prod', '5', '1')
        self.assertNotIn('arn:aws', str(client.writes))
        self.assertNotIn('TF_STATE_BUCKET', str(client.writes))


class AdminTests(unittest.TestCase):
    def test_admin_applies_without_waiting_and_leaves_a_closed_issue(self):
        client = FakeClient(permissions={'requester': 'admin'})
        self.assertEqual(gate(client).run('prod', '5', '1'), 0)
        self.assertEqual(client.state, 'closed')
        self.assertFalse(any(method == 'GET' for method, _, _ in client.writes))
        self.assertTrue(client.writes[0][2]['title'].startswith('Apply by admin: prod'))
        self.assertIn('actions/runs/5/attempts/1', client.writes[0][2]['body'])
        self.assertIn('repository admin', client.writes[1][2]['body'])

    def test_admin_does_not_need_a_second_name_in_the_approver_list(self):
        client = FakeClient(permissions={'requester': 'admin'})
        self.assertEqual(gate(client, DEPLOY_APPROVERS='requester').run('prod', '5', '1'), 0)

    def test_write_access_still_waits_for_a_second_person(self):
        client = FakeClient([[comment('reviewer', 'approve')]], permissions={'requester': 'write'})
        self.assertEqual(gate(client, ticks=[0, 1]).run('prod', '5', '1'), 0)
        self.assertTrue(client.writes[0][2]['title'].startswith('Apply approval:'))
        self.assertIn('Approved by @reviewer', client.writes[-2][2]['body'])

    def test_failed_permission_lookup_falls_back_to_the_gate(self):
        client = FakeClient([[comment('requester', 'approve')]], permissions={'requester': 'error'})
        with self.assertRaises(approval.ApprovalError):
            gate(client, ticks=[0, 10 ** 6]).run('prod', '5', '1')

    def test_re_run_by_a_non_admin_does_not_inherit_the_admin_skip(self):
        client = FakeClient([[]], permissions={'requester': 'admin', 'writer': 'write'})
        with self.assertRaises(approval.ApprovalError):
            gate(client, ticks=[0, 10 ** 6], GITHUB_TRIGGERING_ACTOR='writer').run('prod', '5', '1')
        self.assertTrue(client.writes[0][2]['title'].startswith('Apply approval:'))

    def test_re_run_by_another_admin_keeps_the_skip(self):
        client = FakeClient(permissions={'requester': 'admin', 'owner2': 'admin'})
        self.assertEqual(gate(client, GITHUB_TRIGGERING_ACTOR='owner2').run('prod', '5', '1'), 0)


class WorkflowWiringTests(unittest.TestCase):
    def setUp(self):
        self.workflow = yaml.load((ROOT / '.github/workflows/infra.yml').read_text(encoding='utf-8'),
                                  Loader=yaml.BaseLoader)

    def test_approval_job_runs_only_for_apply_and_holds_no_cloud_permission(self):
        job = self.workflow['jobs']['approval']
        self.assertIn("inputs.operation == 'apply'", job['if'])
        self.assertEqual(job['permissions'], {'contents': 'read', 'issues': 'write'})
        self.assertNotIn('id-token', job['permissions'])
        self.assertFalse(any('configure-aws-credentials' in step.get('uses', '') for step in job['steps']))

    def test_apply_cannot_proceed_without_a_successful_approval(self):
        deploy = self.workflow['jobs']['deploy']
        self.assertIn('approval', deploy['needs'])
        condition = ' '.join(deploy['if'].split())
        self.assertIn("inputs.operation == 'apply' && needs.approval.result == 'success'", condition)
        self.assertIn("inputs.operation != 'apply' && needs.approval.result == 'skipped'", condition)

    def test_plan_and_export_still_skip_the_gate(self):
        job = self.workflow['jobs']['approval']
        for operation in ('plan', 'export', 'validate', 'create-cluster'):
            with self.subTest(operation=operation):
                self.assertNotIn(f"inputs.operation == '{operation}'", job['if'])


if __name__ == '__main__':
    unittest.main()
