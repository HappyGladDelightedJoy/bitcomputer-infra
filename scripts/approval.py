#!/usr/bin/env python3
"""Two-person approval gate for apply, backed by an issue comment.

GitHub Environments carry required reviewers, but deployment protection rules
need a paid plan on private repositories. This keeps the same two-person rule
without one, and leaves the decision in an issue that stays as the audit trail.

The job that runs this holds no cloud credentials. Approvers read the plan run
linked from the issue; that run already printed the reviewed addresses and
actions, and only that summary ever leaves the private plan storage.

Repository admins apply without a second person. Admins can already change the
workflow, the approver list and the branch rules, so the gate never held them;
it only slowed them down. The issue is still opened and closed at once so the
apply stays in the audit trail. Both the actor and the person who triggered the
run must be admins - a re-run keeps the original actor, and without the second
check anyone with write access could re-run an admin's apply unreviewed. If the
permission lookup fails the normal two-person gate applies.
"""
import argparse
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

API = 'https://api.github.com'
APPROVE = {'approve', 'approved', 'lgtm'}
DENY = {'deny', 'denied', 'reject', 'rejected'}
LOGIN = re.compile(r'[A-Za-z0-9](?:[A-Za-z0-9-]{0,37}[A-Za-z0-9])?$')


class ApprovalError(ValueError):
    pass


def require(condition, message):
    if not condition:
        raise ApprovalError(message)


class Client:
    """The only network boundary, so tests can run the real decision logic."""

    def __init__(self, repository, token):
        self.repository = repository
        self.token = token

    def request(self, method, path, payload=None):
        body = None if payload is None else json.dumps(payload).encode()
        request = urllib.request.Request(f'{API}/repos/{self.repository}/{path}', data=body, method=method)
        request.add_header('Authorization', f'Bearer {self.token}')
        request.add_header('Accept', 'application/vnd.github+json')
        request.add_header('X-GitHub-Api-Version', '2022-11-28')
        if body is not None:
            request.add_header('Content-Type', 'application/json')
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                return json.loads(response.read().decode() or 'null')
        except urllib.error.HTTPError as error:
            # The body can echo the request; keep only the status.
            raise ApprovalError(f'GitHub API {method} {path} failed with {error.code}') from None


class Gate:
    def __init__(self, client, env=None, sleep=time.sleep, now=time.monotonic, out=sys.stdout):
        self.client = client
        self.env = dict(os.environ if env is None else env)
        self.sleep = sleep
        self.now = now
        self.out = out

    def setting(self, key, default=''):
        return (self.env.get(key) or default).strip()

    def approvers(self):
        names = [name.strip() for name in self.setting('DEPLOY_APPROVERS').split(',') if name.strip()]
        require(names, 'Set vars.DEPLOY_APPROVERS to the logins allowed to approve an apply.')
        for name in names:
            require(LOGIN.fullmatch(name), f'Invalid approver login: {name}')
        actor = self.setting('GITHUB_ACTOR')
        require(actor, 'GITHUB_ACTOR is missing.')
        others = [name for name in names if name.lower() != actor.lower()]
        require(others, 'The only approver is the requester; an apply needs a second person.')
        return names, actor, others

    def is_admin(self, login):
        try:
            result = self.client.request('GET', f'collaborators/{urllib.parse.quote(login)}/permission')
        except ApprovalError:
            return False
        return isinstance(result, dict) and result.get('permission') == 'admin'

    def admin_actor(self):
        """The admin who may skip the gate, or None."""
        actor = self.setting('GITHUB_ACTOR')
        require(actor, 'GITHUB_ACTOR is missing.')
        triggering = self.setting('GITHUB_TRIGGERING_ACTOR') or actor
        for login in {actor.lower(): actor, triggering.lower(): triggering}.values():
            if not LOGIN.fullmatch(login) or not self.is_admin(login):
                return None
        return actor

    def minutes(self, key, default):
        raw = self.setting(key) or str(default)
        require(raw.isdigit() and 0 < int(raw) <= 24 * 60, f'{key} must be minutes between 1 and 1440.')
        return int(raw)

    def check(self, environment, run_id, attempt):
        require(environment in ('dev', 'prod'), 'Unknown environment.')
        require(str(run_id).isdigit() and str(attempt).isdigit(), 'Plan run id and attempt must be numeric.')
        require(re.fullmatch(r'[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+', self.setting('GITHUB_REPOSITORY') or ''),
                'GITHUB_REPOSITORY is missing.')
        require(re.fullmatch(r'[0-9a-f]{40}', self.setting('GITHUB_SHA') or ''), 'GITHUB_SHA is missing.')
        self.minutes('APPROVAL_TIMEOUT_MINUTES', 60)
        admin = self.admin_actor()
        if admin:
            return None, admin, []
        return self.approvers()

    def body(self, environment, run_id, attempt, others, admin=False):
        server = self.setting('GITHUB_SERVER_URL', 'https://github.com')
        repository = self.setting('GITHUB_REPOSITORY')
        plan = f'{server}/{repository}/actions/runs/{run_id}/attempts/{attempt}'
        apply_run = f'{server}/{repository}/actions/runs/{self.setting("GITHUB_RUN_ID")}'
        listed = ', '.join(f'@{name}' for name in others)
        if admin:
            return (
                f'`{self.setting("GITHUB_ACTOR")}` applied on **{environment}** as a repository admin; '
                'no second approval is required.\n\n'
                f'| | |\n|---|---|\n'
                f'| Environment | `{environment}` |\n'
                f'| Reviewed commit | `{self.setting("GITHUB_SHA")}` |\n'
                f'| Saved plan | [run {run_id} attempt {attempt}]({plan}) |\n'
                f'| Apply run | [{self.setting("GITHUB_RUN_ID")}]({apply_run}) |\n\n'
                'The saved plan run lists the addresses and actions. The apply reuses that stored '
                'binary plan, and a plan containing a delete or replace was already rejected.'
            )
        return (
            f'`{self.setting("GITHUB_ACTOR")}` requested an apply on **{environment}**.\n\n'
            f'| | |\n|---|---|\n'
            f'| Environment | `{environment}` |\n'
            f'| Reviewed commit | `{self.setting("GITHUB_SHA")}` |\n'
            f'| Saved plan | [run {run_id} attempt {attempt}]({plan}) |\n'
            f'| Waiting run | [{self.setting("GITHUB_RUN_ID")}]({apply_run}) |\n\n'
            'Open the saved plan run and read the printed addresses and actions. '
            'That list is the whole change; the apply reuses the stored binary plan and never '
            'creates a new one, and a plan containing a delete or replace was already rejected.\n\n'
            f'{listed}: comment `approve` to release the apply, or `deny` to stop it. '
            'The requester cannot approve their own apply.'
        )

    def decide(self, number, others, actor, deadline, poll):
        allowed = {name.lower() for name in others}
        seen = 0
        while True:
            comments = self.client.request('GET', f'issues/{number}/comments?per_page=100')
            for comment in comments[seen:]:
                login = ((comment.get('user') or {}).get('login') or '')
                word = (comment.get('body') or '').strip().lower()
                if login.lower() == actor.lower() and word in APPROVE:
                    print(f'Ignoring self-approval by {login}.', file=self.out)
                    continue
                if login.lower() not in allowed:
                    continue
                if word in APPROVE:
                    return True, login
                if word in DENY:
                    return False, login
            seen = len(comments)
            if self.now() >= deadline:
                return None, None
            self.sleep(poll)

    def close(self, number, message):
        self.client.request('POST', f'issues/{number}/comments', {'body': message})
        self.client.request('PATCH', f'issues/{number}', {'state': 'closed'})

    def run(self, environment, run_id, attempt):
        names, actor, others = self.check(environment, run_id, attempt)
        if names is None:
            issue = self.client.request('POST', 'issues', {
                'title': f'Apply by admin: {environment} from plan run {run_id}.{attempt}',
                'body': self.body(environment, run_id, attempt, others, admin=True),
            })
            number = issue.get('number')
            require(isinstance(number, int), 'The audit issue was not created.')
            self.close(number, f'@{actor} is a repository admin. The apply job continues without a second approval.')
            print(f'{actor} is a repository admin; no approval needed. Recorded in issue #{number}.', file=self.out)
            return 0
        timeout = self.minutes('APPROVAL_TIMEOUT_MINUTES', 60)
        poll = int(self.setting('APPROVAL_POLL_SECONDS') or '15')
        issue = self.client.request('POST', 'issues', {
            'title': f'Apply approval: {environment} from plan run {run_id}.{attempt}',
            'body': self.body(environment, run_id, attempt, others),
        })
        number = issue.get('number')
        require(isinstance(number, int), 'The approval issue was not created.')
        print(f'Waiting up to {timeout} minutes for approval in issue #{number}. Approvers: {", ".join(names)}',
              file=self.out)
        approved, who = self.decide(number, others, actor, self.now() + timeout * 60, poll)
        if approved:
            self.close(number, f'Approved by @{who}. The apply job continues.')
            print(f'Approved by {who}.', file=self.out)
            return 0
        if approved is False:
            self.close(number, f'Denied by @{who}. The apply job stops.')
            raise ApprovalError(f'Apply denied by {who}.')
        self.close(number, f'No decision within {timeout} minutes. The apply job stops.')
        raise ApprovalError(f'No approval within {timeout} minutes.')


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--environment', required=True)
    parser.add_argument('--plan-run-id', required=True)
    parser.add_argument('--plan-run-attempt', required=True)
    parser.add_argument('--check-only', action='store_true',
                        help='Validate inputs and the approver list without opening an issue.')
    args = parser.parse_args(argv)
    token = os.environ.get('GITHUB_TOKEN', '')
    gate = Gate(Client(os.environ.get('GITHUB_REPOSITORY', ''), token))
    try:
        if args.check_only:
            require(token, 'GITHUB_TOKEN is missing.')
            names, actor, _ = gate.check(args.environment, args.plan_run_id, args.plan_run_attempt)
            if names is None:
                print(f'Approval inputs are valid. {actor} is a repository admin and needs no second approval.')
            else:
                print('Approval inputs and approver list are valid.')
            return 0
        return gate.run(args.environment, args.plan_run_id, args.plan_run_attempt)
    except ApprovalError as error:
        print(f'::error::{error}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
