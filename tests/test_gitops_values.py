"""The GitOps value writer against a snapshot of bitcomputer-gitops main (5th prod build)."""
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


def role_settings():
    return {key: value for key, value in settings().items() if key != 'identity_center'}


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
    def test_a_rebuild_rewrites_the_eight_values_six_urls_and_the_vpc(self):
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

    def test_edge_replaces_only_the_cloudfront_origin(self):
        plan = self.plan('edge')
        plan.write()
        cors = self.load(VALUES)['config']['CORS_ALLOWED_ORIGINS']
        self.assertEqual(cors, 'https://d123.cloudfront.net,https://www.bespin-global.cloud')

    def test_cors_is_left_alone_before_edge(self):
        plan = self.plan('delivery')
        self.assertNotIn('config.CORS_ALLOWED_ORIGINS', [item[1] for item in plan.changes])

    def test_cors_without_a_cloudfront_origin_is_refused(self):
        path = self.gitops / VALUES
        path.write_text(self.text(VALUES).replace('https://d331wlkjtbnsw.cloudfront.net,', ''), encoding='utf-8')
        with self.assertRaises(ValueError) as caught:
            self.plan('edge')
        self.assertIn('exactly one CloudFront origin', str(caught.exception))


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
        text = self.text(VALUES).replace('  efs:\n    # 테라폼 output efs_id\n    fileSystemId: "fs-0ead07f1826b1dcff"',
                                         '  efs: { fileSystemId: "fs-0ead07f1826b1dcff" }')
        path.write_text(text, encoding='utf-8')
        with self.assertRaises(ValueError) as caught:
            self.plan()
        self.assertIn('found 0', str(caught.exception))

    def test_nothing_is_written_when_any_file_is_refused(self):
        (self.gitops / gitops_values.LBC).write_text('spec: {}\n', encoding='utf-8')
        before = self.text(VALUES)
        with self.assertRaises(ValueError):
            gitops_values.Plan(self.gitops, valid_outputs(), context_for(), role_settings()).build().write()
        self.assertEqual(self.text(VALUES), before)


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
        self.git('init', '--bare', '-b', 'main', str(origin), cwd=self.temp.name)
        self.git('init', '-b', 'main', cwd=self.gitops)
        self.git('add', '.', cwd=self.gitops)
        self.git('commit', '-m', 'snapshot', cwd=self.gitops)
        self.git('remote', 'add', 'origin', str(origin), cwd=self.gitops)
        self.git('push', 'origin', 'main', cwd=self.gitops)
        self.origin = origin
        self.gh = []

    def fake_gh(self, argv, **kwargs):
        self.gh.append(argv)
        return subprocess.CompletedProcess(argv, 0, stdout='https://github.com/example/pull/1\n', stderr='')

    def test_a_branch_is_pushed_from_origin_main_and_a_pr_opened(self):
        plan = self.plan()
        with redirect_stdout(io.StringIO()):
            url = gitops_values.open_pull_request(plan, self.gitops, command=self.fake_gh)
        self.assertEqual(url, 'https://github.com/example/pull/1')
        branch = 'infra-values/prod-cluster-aaaaaaa'
        self.assertIn(branch, self.git('branch', '--list', cwd=self.origin))
        shown = self.git('show', f'{branch}:{VALUES}', cwd=self.origin)
        self.assertIn('fs-123abc', shown)
        self.assertEqual(self.gh[0][:3], ['gh', 'pr', 'create'])
        self.assertIn('HappyGladDelightedJoy/bitcomputer-gitops', self.gh[0])

    def test_the_local_checkout_is_left_as_it_was(self):
        before = self.text(VALUES)
        with redirect_stdout(io.StringIO()):
            gitops_values.open_pull_request(self.plan(), self.gitops, command=self.fake_gh)
        self.assertEqual(self.text(VALUES), before)
        self.assertEqual(self.git('status', '--porcelain', cwd=self.gitops), '')
        self.assertEqual(len(self.git('worktree', 'list', cwd=self.gitops).strip().splitlines()), 1)

    def test_no_pr_when_origin_main_already_matches(self):
        self.plan().write()
        self.git('commit', '-am', 'already applied', cwd=self.gitops)
        self.git('push', 'origin', 'main', cwd=self.gitops)
        with redirect_stdout(io.StringIO()):
            url = gitops_values.open_pull_request(self.plan(), self.gitops, command=self.fake_gh)
        self.assertIsNone(url)
        self.assertEqual(self.gh, [])
        self.assertEqual(self.git('branch', '--list', 'infra-values/*', cwd=self.gitops), '')


if __name__ == '__main__':
    unittest.main()
