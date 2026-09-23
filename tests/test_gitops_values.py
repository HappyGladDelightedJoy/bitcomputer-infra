"""The GitOps value writer against a snapshot of bitcomputer-gitops main (5th prod build)."""
from datetime import datetime, timezone
import io
import json
import os
from contextlib import redirect_stdout
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import gitops_values  # noqa: E402
from test_handoff import context_for, settings, valid_outputs  # noqa: E402

FIXTURE = Path(__file__).parent / 'fixtures/gitops-prod'
URL_FILES = ['argocd/platform-bitcomputer.yaml', 'argocd/platform-external-secrets-store.yaml',
             'argocd/platform-gateway-api-crds.yaml', 'argocd/platform-karpenter-resources.yaml',
             'argocd/root-app.yaml', 'bootstrap/root-app.yaml']
VALUES = 'envs/prod/values.yaml'
OTEL_DB_TEXT = """# 클러스터 Collector sql_query 수신기의 접속 대상. 비밀이 아닌 값만 둔다.
apiVersion: v1
kind: ConfigMap
metadata:
  name: otel-db
  namespace: observability
data:
  # 테라폼 output rds_address
  OTEL_DB_HOST: "emr-platform-prod-rds.cdmawa6egx1q.ap-northeast-2.rds.amazonaws.com"
"""
FIRST = datetime(2026, 9, 13, 1, 2, 3, tzinfo=timezone.utc)
SECOND = datetime(2026, 9, 14, 4, 5, 6, tzinfo=timezone.utc)


def role_settings(environment='prod'):
    return {key: value for key, value in settings(environment).items() if key != 'identity_center'}


class Base(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.gitops = Path(self.temp.name) / 'gitops'
        shutil.copytree(FIXTURE, self.gitops)

    def plan(self, stage='cluster', outputs=None, extra=None):
        return gitops_values.Plan(self.gitops, outputs or valid_outputs('prod', stage), context_for('prod', stage),
                                  extra if extra is not None else role_settings()).build()

    def text(self, relative):
        return (self.gitops / relative).read_text(encoding='utf-8')

    def load(self, relative):
        return yaml.safe_load(self.text(relative))


class WriterTests(Base):
    def test_a_rebuild_rewrites_the_values_six_urls_and_the_vpc(self):
        plan = self.plan()
        what = sorted(item[1] for item in plan.changes)
        self.assertEqual(what.count('repoURL'), 6)
        self.assertIn('vpcId', what)
        for path in gitops_values.VALUE_PATHS:
            self.assertIn('.'.join(path), what)
        self.assertEqual(sorted(plan.texts), sorted([VALUES, gitops_values.LBC, *URL_FILES]))

    def test_written_values_match_the_handoff_mapping(self):
        plan = self.plan()
        plan.write()
        values = self.load(VALUES)
        self.assertEqual(values['config']['MYSQL_HOST'], 'database.example.amazonaws.com')
        self.assertEqual(values['config']['SPRING_RABBITMQ_HOST'], 'broker.mq.ap-northeast-2.amazonaws.com')
        self.assertEqual(values['storage']['efs']['fileSystemId'], 'fs-123abc')
        self.assertEqual(values['storage']['efs']['accessPoints'],
                         {'images': 'fsap-123abc', 'certificates': 'fsap-456def'})
        self.assertEqual(values['serviceAccounts']['llmGateway']['roleArn'], role_settings()['llm_gateway_role_arn'])
        lbc = self.load(gitops_values.LBC)
        self.assertEqual(lbc['spec']['source']['helm']['valuesObject']['vpcId'], 'vpc-123abc')
        for relative in URL_FILES:
            self.assertIn(valid_outputs()['argocd_gitops_repo_url']['value'], self.text(relative))

    def test_only_the_value_lines_change_and_comments_survive(self):
        before = {relative: self.text(relative).split('\n') for relative in [VALUES, gitops_values.LBC, *URL_FILES]}
        plan = self.plan()
        plan.write()
        changed = 0
        for relative, lines in before.items():
            after = self.text(relative).split('\n')
            self.assertEqual(len(after), len(lines), relative)
            diff = [(old, new) for old, new in zip(lines, after) if old != new]
            changed += len(diff)
            for old, new in diff:
                self.assertFalse(old.lstrip().startswith('#'), f'{relative}: a comment line changed')
        self.assertEqual(changed, len(plan.changes))
        self.assertIn('# 테라폼 output efs_id', self.text(VALUES))

    def test_image_tags_and_every_other_value_are_untouched(self):
        original = self.load(VALUES)
        self.plan().write()
        values = self.load(VALUES)
        self.assertEqual(values['apps'], original['apps'])
        self.assertEqual(values['config']['CORS_ALLOWED_ORIGINS'], original['config']['CORS_ALLOWED_ORIGINS'])

    def test_a_second_run_changes_nothing(self):
        self.plan().write()
        again = self.plan()
        self.assertEqual(again.changes, [])
        self.assertIn('nothing to change', again.summary())

    def test_files_are_written_with_lf(self):
        self.plan().write()
        self.assertNotIn(b'\r\n', (self.gitops / VALUES).read_bytes())

    def test_no_phase_touches_the_cors_allow_list(self):
        """The allow list names the custom domain, which outlives any one build."""
        original = self.load(VALUES)['config']['CORS_ALLOWED_ORIGINS']
        for stage in ('cluster', 'delivery', 'edge'):
            with self.subTest(stage=stage):
                plan = self.plan(stage)
                self.assertNotIn('config.CORS_ALLOWED_ORIGINS', [item[1] for item in plan.changes])
                plan.write()
                self.assertEqual(self.load(VALUES)['config']['CORS_ALLOWED_ORIGINS'], original)

    def test_edge_changes_nothing_once_the_cluster_phase_is_written(self):
        """Edge used to exist only to move the CloudFront origin; now it has no value to write."""
        self.plan('cluster').write()
        edge = self.plan('edge')
        self.assertEqual(edge.changes, [])
        self.assertIn('nothing to change', edge.summary())


class ObservabilityTests(Base):
    def add_otel_db(self, text=OTEL_DB_TEXT):
        path = self.gitops / gitops_values.OTEL_DB
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding='utf-8', newline='')

    def test_a_checkout_without_the_observability_layout_is_left_alone(self):
        plan = self.plan()
        self.assertNotIn(gitops_values.OTEL_DB, plan.texts)
        self.assertFalse((self.gitops / gitops_values.OTEL_DB).exists())

    def test_the_collector_database_host_follows_the_build(self):
        self.add_otel_db()
        plan = self.plan()
        self.assertIn((gitops_values.OTEL_DB, 'data.OTEL_DB_HOST',
                       'emr-platform-prod-rds.cdmawa6egx1q.ap-northeast-2.rds.amazonaws.com',
                       'database.example.amazonaws.com'), plan.changes)
        plan.write()
        written = self.text(gitops_values.OTEL_DB)
        self.assertEqual(self.load(gitops_values.OTEL_DB)['data'], {'OTEL_DB_HOST': 'database.example.amazonaws.com'})
        self.assertIn('# 테라폼 output rds_address', written)
        self.assertEqual(len(written.split('\n')), len(OTEL_DB_TEXT.split('\n')))
        self.assertEqual(self.plan().changes, [])

    def test_a_config_map_without_the_host_key_is_refused(self):
        self.add_otel_db(OTEL_DB_TEXT.replace('  OTEL_DB_HOST:', '  DB_HOST:'))
        with self.assertRaises(ValueError) as caught:
            self.plan()
        self.assertIn('data.OTEL_DB_HOST', str(caught.exception))

    def test_staged_applications_follow_the_repository_url(self):
        # Collector Application 은 사람이 argocd/ 로 옮길 때까지 staged 에 머문다.
        # 옮기는 날 URL 이 이미 현재 빌드와 맞아 있어야 root 가 바로 sync 한다.
        staged = 'argocd/staged/platform-otel-gateway.yaml'
        (self.gitops / staged).parent.mkdir(parents=True)
        shutil.copyfile(self.gitops / 'argocd/platform-bitcomputer.yaml', self.gitops / staged)
        old = gitops_values.REPO_URL.search(self.text(staged)).group(0)
        new = valid_outputs()['argocd_gitops_repo_url']['value']
        plan = self.plan()
        self.assertIn((staged, 'repoURL', old, new), plan.changes)
        plan.write()
        self.assertIn(new, self.text(staged))
        self.assertNotIn(old, self.text(staged))


class RefusalTests(Base):
    def test_foundation_is_too_early(self):
        with self.assertRaises(ValueError) as caught:
            self.plan('foundation')
        self.assertIn('cluster stage', str(caught.exception))

    def test_an_unknown_llm_gateway_role_is_refused(self):
        with self.assertRaises(ValueError) as caught:
            self.plan(extra={})
        self.assertIn('llm_gateway_role_arn', str(caught.exception))

    def test_two_different_repository_urls_are_refused(self):
        path = self.gitops / 'bootstrap/root-app.yaml'
        path.write_text(self.text('bootstrap/root-app.yaml').replace('c4b957ba', 'deadbeef'), encoding='utf-8')
        with self.assertRaises(ValueError) as caught:
            self.plan()
        self.assertIn('found 2', str(caught.exception))
        self.assertEqual(self.load('bootstrap/root-app.yaml')['spec']['source']['repoURL'].count('deadbeef'), 1)

    def test_a_missing_value_key_is_refused(self):
        path = self.gitops / VALUES
        path.write_text(self.text(VALUES).replace('    fileSystemId:', '    fileSystemIdOld:'), encoding='utf-8')
        with self.assertRaises(ValueError) as caught:
            self.plan()
        self.assertIn('storage.efs.fileSystemId', str(caught.exception))

    def test_a_flow_mapping_is_not_guessed_at(self):
        path = self.gitops / VALUES
        text = self.text(VALUES).replace(
            '  efs:\n    # 테라폼 output efs_id\n    fileSystemId: "fs-0ead07f1826b1dcff"\n'
            '    accessPoints:\n      images: "fsap-00000000000000000"\n'
            '      certificates: "fsap-11111111111111111"',
            '  efs: { fileSystemId: "fs-0ead07f1826b1dcff", accessPoints: { images: '
            '"fsap-00000000000000000", certificates: "fsap-11111111111111111" } }')
        path.write_text(text, encoding='utf-8')
        with self.assertRaises(ValueError) as caught:
            self.plan()
        self.assertIn('found 0', str(caught.exception))

    def test_a_dev_context_does_not_touch_the_prod_argocd_files(self):
        # envs/dev exists, but argocd/ and bootstrap/ are prod's: a dev build must not
        # point the prod load balancer controller at the dev VPC.
        (self.gitops / 'envs/dev').mkdir()
        shutil.copyfile(self.gitops / VALUES, self.gitops / 'envs/dev/values.yaml')
        files = sorted(p for p in self.gitops.rglob('*') if p.is_file())
        before = {p: p.read_bytes() for p in files}
        with self.assertRaises(ValueError) as caught:
            gitops_values.Plan(self.gitops, valid_outputs('dev', 'cluster'), context_for('dev', 'cluster'),
                               role_settings('dev')).build().write()
        self.assertIn('emr-platform-prod, not emr-platform-dev', str(caught.exception))
        self.assertEqual(sorted(p for p in self.gitops.rglob('*') if p.is_file()), files)
        self.assertEqual({p: p.read_bytes() for p in files}, before)

    def test_nothing_is_written_when_any_file_is_refused(self):
        # The last file is refused after values.yaml and the repoURLs were already staged.
        lbc = self.gitops / gitops_values.LBC
        lbc.write_text(self.text(gitops_values.LBC).replace('vpcId:', 'vpcIdOld:'), encoding='utf-8')
        before = self.text(VALUES)
        plan = gitops_values.Plan(self.gitops, valid_outputs(), context_for(), role_settings())
        with self.assertRaises(ValueError) as caught:
            plan.build().write()
        self.assertIn('vpcId', str(caught.exception))
        self.assertIn(VALUES, plan.texts)
        self.assertEqual(self.text(VALUES), before)


class DocumentationTests(unittest.TestCase):
    def test_the_docstring_names_where_the_default_inputs_come_from(self):
        doc = gitops_values.__doc__
        for phrase in ('build/deploy/outputs.json', 'build/deploy/context.json',
                       'scripts/local_inputs.py handoff-inputs', 'deploy.py export',
                       '--outputs', '--context'):
            self.assertIn(phrase, doc)
        # The named producer has to exist, or the docstring sends the operator nowhere.
        self.assertTrue((Path(gitops_values.ROOT) / 'scripts/local_inputs.py').is_file())


class CliTests(Base):
    def run_main(self, *extra):
        folder = Path(self.temp.name)
        (folder / 'outputs.json').write_text(json.dumps(valid_outputs()), encoding='utf-8')
        (folder / 'context.json').write_text(json.dumps(context_for()), encoding='utf-8')
        (folder / 'settings.json').write_text(json.dumps(role_settings()), encoding='utf-8')
        out = io.StringIO()
        with redirect_stdout(out):
            code = gitops_values.main(['--gitops-dir', str(self.gitops), '--outputs', str(folder / 'outputs.json'),
                                       '--context', str(folder / 'context.json'),
                                       '--settings', str(folder / 'settings.json'), *extra])
        return code, out.getvalue()

    def test_without_write_nothing_changes(self):
        before = self.text(VALUES)
        code, out = self.run_main()
        self.assertEqual(code, 0)
        self.assertIn('value(s) differ', out)
        self.assertEqual(self.text(VALUES), before)

    def test_write_writes(self):
        code, out = self.run_main('--write')
        self.assertEqual(code, 0)
        self.assertIn('wrote 8 file(s)', out)
        self.assertEqual(self.load(VALUES)['storage']['efs']['fileSystemId'], 'fs-123abc')


class PullRequestTests(Base):
    """A real git origin in a temporary directory; only gh is fake."""

    def git(self, *args, cwd):
        return subprocess.run(['git', *args], cwd=cwd, check=True, capture_output=True, text=True, encoding='utf-8').stdout

    def setUp(self):
        super().setUp()
        identity = {'GIT_AUTHOR_NAME': 'test', 'GIT_AUTHOR_EMAIL': 'test@example.com',
                    'GIT_COMMITTER_NAME': 'test', 'GIT_COMMITTER_EMAIL': 'test@example.com',
                    'GIT_CONFIG_GLOBAL': os.devnull, 'GIT_CONFIG_NOSYSTEM': '1'}
        patcher = patch.dict(os.environ, identity)
        patcher.start()
        self.addCleanup(patcher.stop)
        origin = Path(self.temp.name) / 'origin.git'
        self.git('init', '--bare', '-b', 'release', str(origin), cwd=self.temp.name)
        self.git('init', '-b', 'release', cwd=self.gitops)
        self.git('add', '.', cwd=self.gitops)
        self.git('commit', '-m', 'snapshot', cwd=self.gitops)
        self.git('remote', 'add', 'origin', str(origin), cwd=self.gitops)
        self.git('push', 'origin', 'release', cwd=self.gitops)
        self.origin = origin
        self.gh = []

    def fake_gh(self, argv, **kwargs):
        self.gh.append(argv)
        return subprocess.CompletedProcess(argv, 0, stdout='https://github.com/example/pull/1\n', stderr='')

    def open(self, plan=None, now=FIRST, command=None):
        with redirect_stdout(io.StringIO()):
            return gitops_values.open_pull_request(plan or self.plan(), self.gitops,
                                                   command=command or self.fake_gh, now=now)

    def local_branches(self):
        return self.git('branch', '--list', 'infra-values/*', cwd=self.gitops)

    def worktrees(self):
        return len(self.git('worktree', 'list', cwd=self.gitops).strip().splitlines())

    def test_a_branch_is_pushed_from_origin_main_and_a_pr_opened(self):
        url = self.open()
        self.assertEqual(url, 'https://github.com/example/pull/1')
        branch = 'infra-values/prod-cluster-aaaaaaa-20260913010203'
        self.assertIn(branch, self.git('branch', '--list', cwd=self.origin))
        shown = self.git('show', f'{branch}:{VALUES}', cwd=self.origin)
        self.assertIn('fs-123abc', shown)
        self.assertEqual(self.gh[0][:3], ['gh', 'pr', 'create'])
        self.assertIn('HappyGladDelightedJoy/bitcomputer-gitops', self.gh[0])
        self.assertEqual(self.gh[0][self.gh[0].index('--head') + 1], branch)

    def test_no_local_branch_is_left_after_a_pull_request(self):
        self.open()
        self.assertEqual(self.local_branches(), '')
        self.assertEqual(self.worktrees(), 1)

    def test_the_same_build_opens_a_second_pull_request_after_the_first_is_merged(self):
        self.open(now=FIRST)
        first = self.gh[0][self.gh[0].index('--head') + 1]
        # A squash merge: main gets the same change as a new commit, not the branch's history,
        # so the merged branch left on origin cannot be fast-forwarded from the new main.
        self.git('fetch', 'origin', cwd=self.gitops)
        self.git('merge', '--squash', f'origin/{first}', cwd=self.gitops)
        self.git('commit', '-m', 'squash merge', cwd=self.gitops)
        self.git('push', 'origin', 'release', cwd=self.gitops)
        outputs = valid_outputs('prod', 'cluster')
        outputs['efs_id']['value'] = 'fs-456def'
        url = self.open(self.plan(outputs=outputs), now=SECOND)
        self.assertEqual(url, 'https://github.com/example/pull/1')
        second = self.gh[1][self.gh[1].index('--head') + 1]
        self.assertEqual(second, 'infra-values/prod-cluster-aaaaaaa-20260914040506')
        self.assertNotEqual(first, second)
        remote = self.git('branch', '--list', cwd=self.origin)
        self.assertIn(first, remote)
        self.assertIn(second, remote)
        self.assertIn('fs-456def', self.git('show', f'{second}:{VALUES}', cwd=self.origin))
        self.assertEqual(self.local_branches(), '')
        self.assertEqual(self.worktrees(), 1)

    def test_a_failed_gh_after_the_push_leaves_no_branch_or_worktree(self):
        def failing_gh(argv, **kwargs):
            raise subprocess.CalledProcessError(1, argv, stderr='gh: not logged in')
        with self.assertRaises(subprocess.CalledProcessError):
            self.open(command=failing_gh)
        self.assertIn('infra-values/prod-cluster-aaaaaaa-20260913010203', self.git('branch', '--list', cwd=self.origin))
        self.assertEqual(self.local_branches(), '')
        self.assertEqual(self.worktrees(), 1)

    def test_the_temporary_folder_is_removed_when_worktree_add_fails(self):
        real, made = tempfile.mkdtemp, []

        def blocked_mkdtemp(**kwargs):
            # A leftover checkout directory makes git worktree add refuse the path.
            folder = Path(real(dir=self.temp.name, **kwargs))
            (folder / 'checkout').mkdir()
            (folder / 'checkout/stray').write_text('x', encoding='utf-8')
            made.append(folder)
            return str(folder)
        with patch.object(gitops_values.tempfile, 'mkdtemp', blocked_mkdtemp):
            with self.assertRaises(subprocess.CalledProcessError) as caught:
                self.open()
        self.assertIn('worktree', caught.exception.cmd)
        self.assertEqual(len(made), 1)
        self.assertFalse(made[0].exists())
        self.assertEqual(self.local_branches(), '')
        self.assertEqual(self.worktrees(), 1)

    def test_the_local_checkout_is_left_as_it_was(self):
        before = self.text(VALUES)
        self.open()
        self.assertEqual(self.text(VALUES), before)
        self.assertEqual(self.git('status', '--porcelain', cwd=self.gitops), '')
        self.assertEqual(self.worktrees(), 1)

    def test_no_pr_when_origin_main_already_matches(self):
        self.plan().write()
        self.git('commit', '-am', 'already applied', cwd=self.gitops)
        self.git('push', 'origin', 'release', cwd=self.gitops)
        url = self.open()
        self.assertIsNone(url)
        self.assertEqual(self.gh, [])
        self.assertEqual(self.local_branches(), '')


if __name__ == '__main__':
    unittest.main()
