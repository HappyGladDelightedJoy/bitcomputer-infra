"""Offline checks for the Bastion bootstrap step and its approval wiring."""
import base64
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import cluster_bootstrap  # noqa: E402
import handoff  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
CLUSTER = 'emr-platform-prod'
CLUSTER_ARN = f'arn:aws:eks:ap-northeast-2:987622176301:cluster/{CLUSTER}'
REPO_URL = ('https://codeconnections.ap-northeast-2.amazonaws.com/git-http/987622176301/'
            'ap-northeast-2/57e2b003-f1fe-4c23-901d-26d448893bee/HappyGladDelightedJoy/bitcomputer-gitops.git')
APPLIED = ('present secret in-cluster\n'
           'present appproject default\n'
           'present application root\n')


def rendered():
    return handoff.bootstrap_manifests(
        {'argocd_cluster_arn': CLUSTER_ARN, 'argocd_gitops_repo_url': REPO_URL},
        {'environment': 'prod'})


class FakeAws:
    def __init__(self, overrides=None, output=APPLIED):
        self.calls = []
        self.overrides = dict(overrides or {})
        self.output = output

    def canned(self, service, operation):
        return {
            ('ec2', 'describe-instances'): {'Reservations': [{'Instances': [{'InstanceId': 'i-0bastion'}]}]},
            ('ssm', 'send-command'): {'Command': {'CommandId': 'c-1'}},
            ('ssm', 'get-command-invocation'): {'Status': 'Success', 'StandardOutputContent': self.output},
        }.get((service, operation), {})

    def __call__(self, argv):
        self.calls.append(argv)
        service, operation = argv[1], argv[2]
        return json.dumps(self.overrides.get((service, operation), self.canned(service, operation)))

    def payload(self):
        """The decoded manifest bundle that was sent to the Bastion."""
        sent = [argv for argv in self.calls if argv[1:3] == ['ssm', 'send-command']]
        commands = json.loads(sent[0][sent[0].index('--parameters') + 1])['commands']
        line = next(line for line in commands if 'base64 -d' in line)
        # printf '%s' '<encoded>' > /tmp/...
        encoded = line.split("'")[3]
        return base64.b64decode(encoded).decode('utf-8')


class Harness:
    def __init__(self, files=None):
        self.folder = tempfile.TemporaryDirectory()
        self.root = Path(self.folder.name)
        (self.root / 'deployment').mkdir()
        (self.root / 'deployment/prod.json').write_text(
            json.dumps({'environment': 'prod', 'region': 'ap-northeast-2', 'cluster_name': CLUSTER}),
            encoding='utf-8')
        handoff_dir = self.root / 'build/handoff'
        handoff_dir.mkdir(parents=True)
        for name, document in (files if files is not None else rendered()).items():
            (handoff_dir / name).write_text(yaml.safe_dump(document, sort_keys=False), encoding='utf-8')

    def bootstrap(self, aws=None):
        return cluster_bootstrap.Bootstrap(root=self.root, command=aws or FakeAws(),
                                           sleep=lambda _seconds: None, out=io.StringIO())

    def close(self):
        self.folder.cleanup()


class RenderTests(unittest.TestCase):
    def test_the_rendered_objects_match_the_allow_list(self):
        identities = set()
        for document in rendered().values():
            metadata = document['metadata']
            identities.add((document['apiVersion'], document['kind'],
                            metadata['namespace'], metadata['name']))
        self.assertEqual(identities, cluster_bootstrap.ALLOWED)

    def test_terraform_values_reach_the_objects(self):
        documents = rendered()
        self.assertEqual(documents['bootstrap-cluster.yaml']['stringData']['server'], CLUSTER_ARN)
        self.assertEqual(documents['bootstrap-root-app.yaml']['spec']['source']['repoURL'], REPO_URL)

    def test_root_keeps_the_cascade_finalizer(self):
        # Without it a deleted root leaves its children running and unmanaged.
        self.assertIn('resources-finalizer.argocd.argoproj.io',
                      rendered()['bootstrap-root-app.yaml']['metadata']['finalizers'])


class BootstrapTests(unittest.TestCase):
    def setUp(self):
        self.harness = Harness()
        self.addCleanup(self.harness.close)

    def test_the_three_objects_are_sent_and_confirmed(self):
        aws = FakeAws()
        self.assertEqual(self.harness.bootstrap(aws).run(), 0)
        body = aws.payload()
        for kind in ('kind: Secret', 'kind: AppProject', 'kind: Application'):
            self.assertIn(kind, body)

    def test_the_cluster_secret_precedes_the_root_application(self):
        aws = FakeAws()
        self.harness.bootstrap(aws).run()
        body = aws.payload()
        self.assertLess(body.index('kind: Secret'), body.index('kind: AppProject'))
        self.assertLess(body.index('kind: AppProject'), body.index('kind: Application'))

    def test_an_object_outside_the_allow_list_is_refused(self):
        files = rendered()
        files['bootstrap-appproject.yaml'] = {
            'apiVersion': 'v1', 'kind': 'ServiceAccount',
            'metadata': {'name': 'default', 'namespace': 'kube-system'}}
        harness = Harness(files)
        self.addCleanup(harness.close)
        aws = FakeAws()
        with self.assertRaises(cluster_bootstrap.BootstrapError) as caught:
            harness.bootstrap(aws).run()
        self.assertIn('not an allowed bootstrap object', str(caught.exception))
        self.assertEqual(aws.calls, [])

    def test_a_renamed_object_is_refused(self):
        files = rendered()
        files['bootstrap-root-app.yaml']['metadata']['name'] = 'root-two'
        harness = Harness(files)
        self.addCleanup(harness.close)
        with self.assertRaises(cluster_bootstrap.BootstrapError):
            harness.bootstrap().run()

    def test_a_second_document_smuggled_into_a_file_is_refused(self):
        harness = Harness()
        self.addCleanup(harness.close)
        path = harness.root / 'build/handoff/bootstrap-cluster.yaml'
        path.write_text(path.read_text(encoding='utf-8') + '---\nkind: ClusterRoleBinding\n', encoding='utf-8')
        with self.assertRaises(cluster_bootstrap.BootstrapError) as caught:
            harness.bootstrap().run()
        self.assertIn('exactly one document', str(caught.exception))

    def test_a_missing_render_stops_before_any_aws_call(self):
        harness = Harness()
        self.addCleanup(harness.close)
        (harness.root / 'build/handoff/bootstrap-root-app.yaml').unlink()
        aws = FakeAws()
        with self.assertRaises(cluster_bootstrap.BootstrapError):
            harness.bootstrap(aws).run()
        self.assertEqual(aws.calls, [])

    def test_a_failed_command_names_the_likely_cause(self):
        aws = FakeAws({('ssm', 'get-command-invocation'): {'Status': 'Failed'}})
        with self.assertRaises(cluster_bootstrap.BootstrapError) as caught:
            self.harness.bootstrap(aws).run()
        self.assertIn('cluster admin', str(caught.exception))

    def test_an_object_missing_afterwards_fails_the_run(self):
        aws = FakeAws(output='present secret in-cluster\npresent appproject default\n')
        with self.assertRaises(cluster_bootstrap.BootstrapError) as caught:
            self.harness.bootstrap(aws).run()
        self.assertIn('application', str(caught.exception))

    def test_an_ambiguous_bastion_is_refused(self):
        aws = FakeAws({('ec2', 'describe-instances'): {'Reservations': [
            {'Instances': [{'InstanceId': 'i-a'}, {'InstanceId': 'i-b'}]}]}})
        with self.assertRaises(cluster_bootstrap.BootstrapError):
            self.harness.bootstrap(aws).run()


class WorkflowTests(unittest.TestCase):
    def workflow(self):
        return yaml.load((ROOT / '.github/workflows/infra.yml').read_text(encoding='utf-8'),
                         Loader=yaml.BaseLoader)

    def test_bootstrap_cluster_is_a_dispatch_operation(self):
        options = self.workflow()['on']['workflow_dispatch']['inputs']['operation']['options']
        self.assertIn('bootstrap-cluster', options)

    def test_the_approval_gate_covers_bootstrap_cluster(self):
        condition = self.workflow()['jobs']['approval']['if']
        self.assertIn("inputs.operation == 'bootstrap-cluster'", condition)

    def test_the_job_runs_only_after_a_successful_approval(self):
        job = self.workflow()['jobs']['cluster-bootstrap']
        self.assertIn("needs.approval.result == 'success'", job['if'])
        self.assertEqual(job['needs'], ['manual-guard', 'approval'])

    def test_a_reviewed_commit_must_be_confirmed(self):
        guard = yaml.dump(self.workflow()['jobs']['manual-guard'])
        self.assertIn('bootstrap-cluster', guard)

    def test_the_job_never_applies_terraform(self):
        steps = yaml.dump(self.workflow()['jobs']['cluster-bootstrap']['steps'])
        self.assertIn('cluster_bootstrap.py', steps)
        self.assertIn('deploy.py export', steps)
        self.assertNotIn('deploy.py apply', steps)
        self.assertNotIn('deploy.py plan', steps)


if __name__ == '__main__':
    unittest.main()
