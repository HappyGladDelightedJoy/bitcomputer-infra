#!/usr/bin/env python3
"""Write the per-build infrastructure values into a bitcomputer-gitops checkout.

Every rebuild changes the same handful of identifiers, and until now a person copied
them by hand from terraform output into eight files - a missed CORS origin once turned
every browser request into a 403. This rewrites exactly those lines and nothing else:

    envs/<env>/values.yaml   MYSQL_HOST, REDIS_HOST, RABBITMQ_HOST, SPRING_RABBITMQ_HOST,
                             externalSecrets rds/mq secretArn, storage efs fileSystemId,
                             serviceAccounts llmGateway roleArn,
                             CORS_ALLOWED_ORIGINS' CloudFront entry (edge only)
    argocd/*, argocd/staged/*, bootstrap/*   the CodeConnections repoURL
    argocd/platform-aws-load-balancer-controller.yaml   vpcId
    platform/observability/otel-db.yaml   data.OTEL_DB_HOST (only once the observability layout is on main)

Values come from handoff.update_values, the same mapping the CI handoff renders. Edits
are line-level so comments and layout survive; after editing, every file is parsed
again and must equal the original with only those values changed. argocd/ and
bootstrap/ belong to the prod cluster alone, so a context naming any other cluster is
refused before anything is staged.

    python scripts/gitops_values.py --gitops-dir ../bitcomputer-gitops            # show
    python scripts/gitops_values.py --gitops-dir ../bitcomputer-gitops --write    # write
    python scripts/gitops_values.py --gitops-dir ../bitcomputer-gitops --pr       # branch, commit, PR

--pr works in a detached temporary worktree off origin/main, pushes a new branch named
for the build and the current UTC time, and opens a pull request; no local branch is
created, so the same build can open another pull request later. Merging stays with a
person: that click is the moment prod changes.

Inputs default to build/deploy/outputs.json and build/deploy/context.json. Locally
scripts/local_inputs.py handoff-inputs produces them; in CI
deploy.py export or apply does. --outputs and --context override either path. Settings
default to deployment/handoff-<env>.json, and the llm-gateway role is read from the
eksctl stack when the settings do not name it.
"""
import argparse
import copy
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

import yaml

if __package__:
    from .handoff import ensure, update_values, validate
    from .handoff_gitops import resolve_role
else:
    from handoff import ensure, update_values, validate
    from handoff_gitops import resolve_role

ROOT = Path(__file__).resolve().parents[1]
REPOSITORY = 'HappyGladDelightedJoy/bitcomputer-gitops'
REPO_URL = re.compile(r'https://codeconnections\.[a-z0-9-]+\.amazonaws\.com/git-http/\d{12}/[a-z0-9-]+/'
                      r'[A-Za-z0-9-]+/HappyGladDelightedJoy/bitcomputer-gitops\.git')
CLOUDFRONT = re.compile(r'https://[a-z0-9]+\.cloudfront\.net')
LBC = 'argocd/platform-aws-load-balancer-controller.yaml'
OTEL_DB = 'platform/observability/otel-db.yaml'
OTEL_DB_HOST = ('data', 'OTEL_DB_HOST')
VALUE_PATHS = (
    ('config', 'MYSQL_HOST'),
    ('config', 'REDIS_HOST'),
    ('config', 'RABBITMQ_HOST'),
    ('config', 'SPRING_RABBITMQ_HOST'),
    ('externalSecrets', 'rds', 'secretArn'),
    ('externalSecrets', 'mq', 'secretArn'),
    ('storage', 'efs', 'fileSystemId'),
    ('serviceAccounts', 'llmGateway', 'roleArn'),
)
CORS = ('config', 'CORS_ALLOWED_ORIGINS')
KEY = re.compile(r'([A-Za-z0-9_.-]+):(?:\s|$)')
SCALAR = re.compile(r'^(?P<head>\s*[A-Za-z0-9_.-]+:[ \t]*)'
                    r'(?P<value>"(?:[^"\\]|\\.)*"|\'[^\']*\'|[^\s#"\'][^#]*?)'
                    r'(?P<tail>[ \t]+#.*)?$')


def dig(document, path):
    for key in path:
        ensure(isinstance(document, dict) and key in document, f'Missing {".".join(path)}')
        document = document[key]
    return document


def place(document, path, value):
    for key in path[:-1]:
        document = document[key]
    document[path[-1]] = value


def locate(lines, path):
    """Index of the line holding a block-mapping key path. Flow mappings are not followed."""
    stack, found = [], []
    for index, line in enumerate(lines):
        stripped = line.lstrip(' ')
        if not stripped or stripped.startswith('#') or stripped.startswith('- '):
            continue
        match = KEY.match(stripped)
        if not match:
            continue
        indent = len(line) - len(stripped)
        while stack and stack[-1][0] >= indent:
            stack.pop()
        stack.append((indent, match.group(1)))
        if tuple(key for _, key in stack) == path:
            found.append(index)
    ensure(len(found) == 1, f'Expected {".".join(path)} exactly once, found {len(found)}')
    return found[0]


def rewrite_scalar(line, value):
    match = SCALAR.match(line)
    ensure(match is not None, 'Unsupported value layout; edit that line by hand')
    old = match.group('value')
    quote = old[0] if old[0] in '"\'' else ''
    ensure(not quote or quote not in value, 'A value contains its own quote character')
    return f'{match.group("head")}{quote}{value}{quote}{match.group("tail") or ""}'


class Plan:
    def __init__(self, root, outputs, context, settings):
        self.root = Path(root)
        self.data = validate(outputs, context)
        ensure(context['stage'] != 'foundation',
               'GitOps values need the cluster stage: the llm-gateway role exists only after eksctl creates it')
        ensure('llm_gateway_role_arn' in settings, 'llm_gateway_role_arn is unknown; run after eksctl created the stack')
        self.outputs, self.context, self.settings = outputs, context, settings
        self.expected = update_values({}, outputs, context, settings)
        self.changes = []   # (file, what, old, new)
        self.texts = {}     # file -> new text

    def read(self, relative):
        path = self.root / relative
        ensure(path.is_file() and not path.is_symlink(), f'{relative} is missing from the GitOps checkout')
        return path.read_text(encoding='utf-8')

    def values(self):
        relative = f'envs/{self.context["environment"]}/values.yaml'
        text = self.read(relative)
        original = yaml.safe_load(text)
        lines = text.split('\n')
        target = copy.deepcopy(original)
        for path in VALUE_PATHS:
            new = dig(self.expected, path)
            old = dig(original, path)
            if old == new:
                continue
            index = locate(lines, path)
            lines[index] = rewrite_scalar(lines[index], new)
            place(target, path, new)
            self.changes.append((relative, '.'.join(path), old, new))
        if 'cloudfront_domain_name' in self.data:
            old = dig(original, CORS)
            entries = [entry.strip() for entry in old.split(',')]
            distributions = [entry for entry in entries if CLOUDFRONT.fullmatch(entry)]
            ensure(len(distributions) == 1,
                   f'CORS_ALLOWED_ORIGINS must hold exactly one CloudFront origin, found {len(distributions)}')
            new = ','.join(f'https://{self.data["cloudfront_domain_name"]}' if CLOUDFRONT.fullmatch(entry) else entry
                           for entry in entries)
            if new != old:
                index = locate(lines, CORS)
                lines[index] = rewrite_scalar(lines[index], new)
                place(target, CORS, new)
                self.changes.append((relative, '.'.join(CORS), old, new))
        self.stage(relative, text, '\n'.join(lines), target)

    def repository_urls(self):
        new = self.data['argocd_gitops_repo_url']
        files = sorted(p.relative_to(self.root).as_posix()
                       for directory in ('argocd', 'argocd/staged', 'bootstrap') for p in (self.root / directory).glob('*.yaml'))
        found = {relative: set(REPO_URL.findall(self.read(relative))) for relative in files}
        olds = set().union(*found.values())
        ensure(len(olds) == 1, f'Expected one CodeConnections URL across argocd/ and bootstrap/, found {len(olds)}')
        old = olds.pop()
        if old == new:
            return
        for relative, urls in found.items():
            if not urls:
                continue
            text = self.read(relative)
            target = json.loads(json.dumps(yaml.safe_load(text)).replace(old, new))
            self.stage(relative, text, text.replace(old, new), target)
            self.changes.append((relative, 'repoURL', old, new))

    def vpc(self):
        text = self.read(LBC)
        original = yaml.safe_load(text)
        path = ('spec', 'source', 'helm', 'valuesObject', 'vpcId')
        old, new = dig(original, path), self.data['vpc_id']
        if old == new:
            return
        lines = text.split('\n')
        index = locate(lines, path)
        lines[index] = rewrite_scalar(lines[index], new)
        target = copy.deepcopy(original)
        place(target, path, new)
        self.stage(LBC, text, '\n'.join(lines), target)
        self.changes.append((LBC, 'vpcId', old, new))

    def observability(self):
        # The cluster Collector's sql_query receiver reads the database host from this ConfigMap.
        # A checkout from before the observability layout has no such file; there is nothing to align.
        if not (self.root / OTEL_DB).is_file():
            return
        text = self.read(OTEL_DB)
        original = yaml.safe_load(text)
        old, new = dig(original, OTEL_DB_HOST), self.data['rds_address']
        if old == new:
            return
        lines = text.split('\n')
        index = locate(lines, OTEL_DB_HOST)
        lines[index] = rewrite_scalar(lines[index], new)
        target = copy.deepcopy(original)
        place(target, OTEL_DB_HOST, new)
        self.stage(OTEL_DB, text, '\n'.join(lines), target)
        self.changes.append((OTEL_DB, '.'.join(OTEL_DB_HOST), old, new))

    def stage(self, relative, before, after, target):
        if after == before:
            return
        ensure(yaml.safe_load(after) == target, f'{relative}: the edit changed more than the intended values')
        self.texts[relative] = after

    def cluster(self):
        # argocd/ and bootstrap/ are not per environment: rewriting them for a dev context
        # would point the prod load balancer controller at the dev VPC.
        path = ('spec', 'source', 'helm', 'valuesObject', 'clusterName')
        name = dig(yaml.safe_load(self.read(LBC)), path)
        ensure(name == self.context['cluster_name'],
               f'{LBC} is for {name}, not {self.context["cluster_name"]}; argocd/ and bootstrap/ serve that cluster only')

    def build(self):
        # Refuse a foreign cluster before values() and repository_urls() stage anything.
        self.cluster()
        self.values()
        self.repository_urls()
        self.vpc()
        self.observability()
        return self

    def write(self, root=None):
        root = Path(root or self.root)
        for relative, text in self.texts.items():
            path = root / relative
            ensure(path.resolve().is_relative_to(root.resolve()) and not path.is_symlink(), 'Unsafe GitOps path')
            # newline='' keeps LF on Windows; the GitOps repository is LF.
            path.write_text(text, encoding='utf-8', newline='')

    def summary(self):
        if not self.changes:
            return 'GitOps values already match this build; nothing to change.'
        width = max(len(what) for _, what, _, _ in self.changes)
        lines = [f'{len(self.changes)} value(s) differ from this build:']
        for relative, what, old, new in self.changes:
            lines.append(f'  {relative}  {what:<{width}}  {old} -> {new}')
        return '\n'.join(lines)


def git(*args, cwd):
    return subprocess.run(['git', *args], cwd=cwd, capture_output=True, text=True, encoding='utf-8', check=True).stdout


def open_pull_request(plan, gitops, command=subprocess.run, now=None):
    context = plan.context
    # The GitOps repository keeps merged head branches, and a squash merge leaves main
    # off that branch's history, so reusing a name would be rejected as non-fast-forward.
    # The UTC time makes every run push a branch of its own.
    stamp = (now or datetime.now(timezone.utc)).strftime('%Y%m%d%H%M%S')
    branch = f'infra-values/{context["environment"]}-{context["stage"]}-{context["source_sha"][:7]}-{stamp}'
    git('fetch', 'origin', 'main', cwd=gitops)
    folder = Path(tempfile.mkdtemp(prefix='gitops-values-'))
    worktree = folder / 'checkout'
    try:
        # Detached: no local branch exists to collide with the next run or be left behind.
        git('worktree', 'add', '--detach', str(worktree), 'origin/main', cwd=gitops)
        try:
            # The plan was made against the given checkout; rebuild it on origin/main so a
            # stale local checkout cannot produce a pull request against old content.
            fresh = Plan(worktree, plan.outputs, plan.context, plan.settings).build()
            if not fresh.changes:
                print('origin/main already matches this build; no pull request opened.')
                return None
            fresh.write()
            git('add', *fresh.texts, cwd=worktree)
            title = f'chore({context["environment"]}): {context["stage"]} 단계 인프라 식별자로 값을 맞춘다'
            body = ('infra `scripts/gitops_values.py` 가 terraform output 으로 만든 변경이다.\n\n'
                    f'- 기준: infra `{context["source_sha"]}`, stage `{context["stage"]}`\n\n'
                    '```\n' + fresh.summary() + '\n```\n')
            git('commit', '-m', title, cwd=worktree)
            git('push', 'origin', f'HEAD:refs/heads/{branch}', cwd=worktree)
            result = command(['gh', 'pr', 'create', '--repo', REPOSITORY, '--base', 'main', '--head', branch,
                              '--title', title, '--body', body], cwd=worktree, capture_output=True, text=True,
                             encoding='utf-8', check=True)
            url = result.stdout.strip()
            print(fresh.summary())
            print(f'pull request {url}')
            return url
        finally:
            git('worktree', 'remove', '--force', str(worktree), cwd=gitops)
    finally:
        shutil.rmtree(folder, ignore_errors=True)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--gitops-dir', type=Path, required=True)
    parser.add_argument('--outputs', type=Path, default=ROOT / 'build/deploy/outputs.json')
    parser.add_argument('--context', type=Path, default=ROOT / 'build/deploy/context.json')
    parser.add_argument('--settings', type=Path, default=None)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--write', action='store_true', help='Write into --gitops-dir')
    mode.add_argument('--pr', action='store_true', help='Branch off origin/main, commit, push and open a PR')
    args = parser.parse_args(argv)
    try:
        read = lambda path: json.loads(path.read_text(encoding='utf-8'))
        outputs, context = read(args.outputs), read(args.context)
        settings_path = args.settings or ROOT / 'deployment' / f'handoff-{context.get("environment")}.json'
        settings = read(settings_path) if settings_path.is_file() else {}
        settings = {key: value for key, value in settings.items() if key != 'identity_center'}
        settings = resolve_role(context, settings)
        plan = Plan(args.gitops_dir, outputs, context, settings).build()
        if args.pr:
            open_pull_request(plan, args.gitops_dir)
            return 0
        print(plan.summary())
        if args.write and plan.texts:
            plan.write()
            print(f'wrote {len(plan.texts)} file(s) in {args.gitops_dir}')
    except subprocess.CalledProcessError as exc:
        detail = (exc.stderr or '').strip().splitlines()
        print(f'GitOps values failed: {" ".join(exc.cmd[:3])} exited {exc.returncode}'
              + (f': {detail[-1]}' if detail else ''), file=sys.stderr)
        return 1
    except (ValueError, KeyError, TypeError, OSError, yaml.YAMLError) as exc:
        print(f'GitOps values failed: {exc}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
