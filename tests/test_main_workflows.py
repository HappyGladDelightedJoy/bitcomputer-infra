"""Offline regression checks for main PR routing and actual cloud guards."""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
import yaml

ROOT = Path(__file__).resolve().parents[1]
FILES = ['infra.yml']
FEATURE = 'feat/dev-layers'

def workflow(name):
    return yaml.load((ROOT / '.github/workflows' / name).read_text(encoding='utf-8'), Loader=yaml.BaseLoader)

def run_gate(script, **values):
    bash = 'C:/Program Files/Git/bin/bash.exe' if os.name == 'nt' else shutil.which('bash')
    with tempfile.TemporaryDirectory() as folder:
        output = Path(folder) / 'output'
        output.touch()
        env = dict(os.environ, GITHUB_EVENT_NAME='workflow_dispatch', GITHUB_REF='refs/heads/release',
                   GITHUB_SHA='a'*40, AWS_OPERATIONS_ENABLED='true', GITHUB_OUTPUT=output.as_posix())
        env.update(values)
        result = subprocess.run([bash, '--noprofile', '--norc', '-c', script], cwd=ROOT,
                                env=env, text=True, encoding='utf-8', capture_output=True)
        return result.returncode, output.read_text(), result.stdout + result.stderr

class MainWorkflowTests(unittest.TestCase):
    def test_events(self):
        for name in FILES:
            events = workflow(name)['on']
            with self.subTest(name=name):
                self.assertEqual(events['pull_request']['branches'], ['release'])
                self.assertEqual(set(events['push']['branches']), {'release', FEATURE})
                for event in ('pull_request', 'push'):
                    self.assertNotIn('paths', events[event])
                # PRs from any source are admitted; unrelated push refs are not.
                self.assertNotIn('unrelated-feature', events['push']['branches'])

    def test_dispatch_defaults_do_not_request_cloud(self):
        for name in FILES:
            inputs = workflow(name)['on']['workflow_dispatch']['inputs']
            if name == 'ci.yml':
                self.assertEqual(inputs['publish']['default'], 'false')
            else:
                self.assertEqual(inputs['operation']['default'], 'validate')
                for job in workflow(name)['jobs'].values():
                    if not any(step.get('uses', '').startswith('aws-actions/') for step in job.get('steps', [])):
                        continue
                    for constraint in ("github.event_name == 'workflow_dispatch'", "github.ref == 'refs/heads/release'", "vars.AWS_OPERATIONS_ENABLED == 'true'"):
                        self.assertIn(constraint, job['if'])

    def test_actual_cloud_gate(self):
        found = 0
        for name in FILES:
            for job in workflow(name)['jobs'].values():
                for step in job.get('steps', []):
                    if step.get('id') != 'cloud-guard':
                        continue
                    found += 1
                    script = step['run']
                    defaults = {'OPERATION': 'apply', 'CONFIRM_COMMIT': 'a'*40, 'DEPLOY_ENVIRONMENT': 'dev'}
                    for values, expected in [({}, 0), ({'GITHUB_REF': 'refs/heads/'+FEATURE}, 1),
                            ({'AWS_OPERATIONS_ENABLED': ''}, 1), ({'GITHUB_EVENT_NAME': 'push'}, 1),
                            ({'GITHUB_EVENT_NAME': 'pull_request'}, 1)]:
                        code, _, log = run_gate(script, **(defaults | values))
                        self.assertEqual(code, expected, log)
        self.assertGreater(found, 0)

    def test_mutation_confirmation_and_dev_only_create(self):
        script = workflow('infra.yml')['jobs']['manual-guard']['steps'][0]['run']
        for operation in ('apply', 'create-cluster', 'create-capability'):
            for confirmation, expected in [('', 1), ('b'*40, 1), ('a'*40, 0)]:
                with self.subTest(operation=operation, confirmation=confirmation):
                    code, _, log = run_gate(script, OPERATION=operation,
                                            CONFIRM_COMMIT=confirmation, DEPLOY_ENVIRONMENT='dev')
                    self.assertEqual(code, expected, log)
        code, _, log = run_gate(script, OPERATION='create-cluster', CONFIRM_COMMIT='a'*40, DEPLOY_ENVIRONMENT='prod')
        self.assertEqual(code, 1, log)
        code, _, log = run_gate(script, OPERATION='apply', CONFIRM_COMMIT='a'*40, DEPLOY_ENVIRONMENT='prod')
        self.assertEqual(code, 0, log)

    def test_aws_mutation_stays_consolidated_with_separate_gcp_validation(self):
        self.assertEqual(
            {p.name for p in (ROOT / '.github/workflows').glob('*.yml')},
            {'infra.yml', 'gcp-validate.yml'},
        )
        from scripts.deploy import WORKFLOW
        self.assertEqual(WORKFLOW, '.github/workflows/infra.yml')
        deploy = workflow('infra.yml')['jobs']['deploy']
        runs = '\n'.join(step.get('run', '') for step in deploy['steps'])
        self.assertIn('scripts/deploy.py apply --environment', runs)
        self.assertNotIn('terraform apply', runs)
        self.assertNotIn('create-pull-request', str(deploy))
        self.assertNotIn('create-github-app-token', str(deploy))

if __name__ == '__main__':
    unittest.main()
