"""Exercise orchestration; only AWS, Terraform, and gh process boundaries are fake."""
import copy
from contextlib import redirect_stderr, redirect_stdout
import io
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from scripts.deploy import ROOT, Deployment, DeploymentError, main, run_command
from scripts.deploy_contract import CONTROLLED_VARIABLES

ACCOUNT = '123456789012'
REGION = 'ap-northeast-2'
CLUSTER = 'emr-platform-prod'
CLUSTER_ARN = f'arn:aws:eks:{REGION}:{ACCOUNT}:cluster/{CLUSTER}'
ROLE = f'arn:aws:iam::{ACCOUNT}:role/emr-platform-prod-argocd-capability'
CONNECTION = f'arn:aws:codeconnections:{REGION}:{ACCOUNT}:connection/abc'
ALB = f'arn:aws:elasticloadbalancing:{REGION}:{ACCOUNT}:loadbalancer/app/internal/123'
MQ_LOG = '/aws/amazonmq/broker/b-1234/general'
ENV = dict(AWS_ACCOUNT_ID=ACCOUNT, TF_STATE_BUCKET='private-state-bucket',
           TF_STATE_REGION=REGION, GITHUB_REPOSITORY='owner/infra',
           GITHUB_REF='refs/heads/release', GITHUB_SHA='a' * 40,
           GITHUB_RUN_ID='123', GITHUB_RUN_ATTEMPT='1', GH_TOKEN='test-token')


def outputs(stage='foundation'):
    contract = dict(environment='prod', project_name='emr-platform', region=REGION,
                    cluster_name=CLUSTER, enable_karpenter=stage != 'foundation',
                    enable_bastion_cluster_access=stage != 'foundation',
                    enable_argocd_cluster_access=stage in ('delivery', 'edge'),
                    enable_cloudfront=stage == 'edge', alb_arn=ALB if stage == 'edge' else '',
                    mq_log_group_name='')
    return {key: {'value': value} for key, value in {
        'deployment_contract': contract, 'vpc_id': 'vpc-123',
        'argocd_cluster_arn': CLUSTER_ARN, 'argocd_capability_role_arn': ROLE,
        'argocd_connection_arn': CONNECTION}.items()}


class FakeCommands:
    def __init__(self):
        self.calls = []
        self.store = {}
        self.state = None
        self.account = ACCOUNT
        self.fail = None
        self.plan_json = {'resource_changes': [
            {'address': 'module.network.aws_vpc.main', 'change': {'actions': ['create']}}]}
        self.cluster = dict(name=CLUSTER, arn=CLUSTER_ARN, status='ACTIVE',
                            resourcesVpcConfig={'vpcId': 'vpc-123'},
                            identity={'oidc': {'issuer': f'https://oidc.eks.{REGION}.amazonaws.com/id/ABC'}})
        self.capability = dict(capabilityName='argocd', type='ARGOCD', status='ACTIVE', roleArn=ROLE)
        self.connection_status = 'AVAILABLE'
        self.log_groups = []  # the broker has not written its general log group yet
        self.lb = dict(LoadBalancerArn=ALB, Type='application', Scheme='internal',
                       State={'Code': 'active'}, VpcId='vpc-123')
        self.run = dict(id=123, run_attempt=1, repository={'full_name': 'owner/infra'},
                        path='.github/workflows/infra.yml', event='workflow_dispatch',
                        head_branch='release', head_sha='a' * 40, status='completed', conclusion='success')

    def __call__(self, argv, cwd=None):
        self.calls.append(list(argv))
        if self.fail and self.fail in argv:
            raise DeploymentError('external command failed')
        if argv[0] == 'gh':
            return json.dumps(self.run)
        if argv[0] == 'terraform':
            command = argv[2]
            if command == 'plan':
                values = json.loads(Path(next(a.split('=', 1)[1] for a in argv if a.startswith('-var-file='))).read_text())
                self.plan_json['variables'] = {key: {'value': value} for key, value in values.items()}
                Path(next(a.split('=', 1)[1] for a in argv if a.startswith('-out='))).write_bytes(b'saved binary')
                return 'RAW PLAN MUST NOT BE LOGGED'
            if command == 'show':
                return json.dumps(self.plan_json) if '-json' in argv else 'full sensitive review'
            if command == 'output':
                return json.dumps(outputs('delivery'))
            return ''
        service, operation = argv[1:3]
        def arg(name):
            return argv[argv.index(name) + 1]
        if operation == 'get-caller-identity':
            return json.dumps({'Account': self.account})
        if operation == 'head-bucket':
            return '{}'
        if operation == 'list-objects-v2':
            return json.dumps({'Contents': [{'Key': 'prod/main/terraform.tfstate'}] if self.state else []})
        if operation == 'get-object':
            path = Path(argv[-1])
            data = json.dumps(self.state).encode() if arg('--key') == 'prod/main/terraform.tfstate' else self.store[arg('--key')]
            path.write_bytes(data)
            return '{}'
        if operation == 'put-object':
            self.store[arg('--key')] = Path(arg('--body')).read_bytes()
            return '{}'
        if operation == 'describe-cluster':
            return json.dumps({'cluster': self.cluster})
        if operation == 'get-open-id-connect-provider':
            return json.dumps({'Url': self.cluster['identity']['oidc']['issuer'][8:], 'ClientIDList': ['sts.amazonaws.com']})
        if operation == 'describe-capability':
            return json.dumps({'capability': self.capability})
        if operation == 'describe-access-entry':
            return json.dumps({'accessEntry': {'clusterName': CLUSTER, 'principalArn': ROLE}})
        if operation == 'get-connection':
            return json.dumps({'Connection': {'ConnectionArn': CONNECTION, 'ConnectionStatus': self.connection_status}})
        if operation == 'describe-load-balancers':
            return json.dumps({'LoadBalancers': [self.lb]})
        if operation == 'describe-log-groups':
            return json.dumps({'logGroups': [{'logGroupName': name} for name in self.log_groups]})
        raise AssertionError(f'Unexpected command: {argv}')


class DeployTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.fake = FakeCommands()
        self.env = dict(ENV)
        self.make_checkout(self.root)

    def make_checkout(self, root):
        (root / 'environments/prod').mkdir(parents=True)
        (root / 'deployment').mkdir()
        self.config = dict(environment='prod', region=REGION, cluster_name=CLUSTER,
                           project_name='emr-platform', vpc_cidr='10.0.0.0/16',
                           private_app_subnet_cidrs=['10.0.10.0/24', '10.0.11.0/24', '10.0.12.0/24'],
                           private_data_subnet_cidrs=['10.0.20.0/24', '10.0.21.0/24', '10.0.22.0/24'],
                           enable_access_logs=True)
        self.write_config(root)

    def write_config(self, root=None):
        ((root or self.root) / 'deployment/prod.json').write_text(json.dumps(self.config))

    def deploy(self, root=None, now=1000):
        return Deployment(root or self.root, self.env, self.fake, now=lambda: now)

    def existing(self, stage='foundation'):
        self.fake.state = {'version': 4, 'outputs': outputs(stage)}

    def plan_for_apply(self, stage='foundation'):
        self.deploy().plan('prod', stage)
        target = self.root / 'apply-checkout'
        self.make_checkout(target)
        self.env.update(GITHUB_RUN_ID='456')
        return target

    def test_non_main_and_missing_config_make_no_external_calls(self):
        for change in [('GITHUB_REF', 'refs/heads/feature'), ('AWS_ACCOUNT_ID', '')]:
            with self.subTest(change=change):
                self.env = dict(ENV)
                self.env[change[0]] = change[1]
                with self.assertRaises(ValueError):
                    self.deploy().plan('prod', 'foundation')
                self.assertEqual(self.fake.calls, [])

    def test_export_reads_current_state_without_plan_apply_or_run_lookup(self):
        self.existing('delivery')
        context = self.deploy().export('prod')
        self.assertIsNone(context['plan_run_id'])
        self.assertEqual(context['source_sha'], 'a' * 40)
        self.assertEqual(context['stage'], 'delivery')
        self.assertEqual([c[2] for c in self.fake.calls if c[0] == 'terraform'], ['init', 'output'])
        self.assertFalse(any(c[0] == 'gh' for c in self.fake.calls))
        self.assertTrue((self.root / 'build/deploy/outputs.json').exists())

    def test_export_survives_the_window_before_the_import_is_applied(self):
        """The broker writes its log group between two applies; that is not an inconsistent contract."""
        self.existing('delivery')
        self.fake.state['outputs']['mq_general_log_group'] = {'value': MQ_LOG}
        self.fake.log_groups = [MQ_LOG]
        context = self.deploy().export('prod')
        self.assertEqual(context['stage'], 'delivery')

    def test_export_rejects_missing_foreign_or_inconsistent_state(self):
        cases = [None, {'version': 4, 'outputs': {}}, {'version': 4, 'outputs': outputs()}]
        cases[2]['outputs']['deployment_contract']['value']['environment'] = 'dev'
        for state in cases:
            self.fake.state = state
            with self.assertRaises(ValueError):
                self.deploy().export('prod')
        self.existing('cluster')
        self.fake.state['outputs']['deployment_contract']['value']['enable_bastion_cluster_access'] = False
        with self.assertRaises(ValueError):
            self.deploy().export('prod')
        self.assertFalse(any('init' in c or 'output' in c for c in self.fake.calls))

    def test_export_cli_rejects_selectors_before_credentials(self):
        with patch('scripts.deploy.Deployment', return_value=self.deploy()):
            main(['export', '--environment', 'prod', '--check-only'])
            for option, value in [('--stage', 'foundation'), ('--alb-arn', ALB),
                                  ('--plan-run-id', '123'), ('--plan-run-attempt', '1')]:
                with self.assertRaises(ValueError):
                    main(['export', '--environment', 'prod', option, value, '--check-only'])
        self.assertEqual(self.fake.calls, [])

    def test_check_only_validates_plan_and_apply_inputs_without_external_calls(self):
        with patch('scripts.deploy.Deployment', return_value=self.deploy()):
            main(['plan', '--environment', 'prod', '--stage', 'foundation', '--check-only'])
            main(['apply', '--environment', 'prod', '--plan-run-id', '123',
                  '--plan-run-attempt', '1', '--check-only'])
            with self.assertRaises(ValueError):
                main(['apply', '--environment', 'prod', '--plan-run-id', '../123',
                      '--plan-run-attempt', '1', '--check-only'])
        self.assertEqual(self.fake.calls, [])

    def test_unknown_environment_input_fails_before_calls(self):
        (self.root / 'environments/prod/variables.tf').write_text(
            '\n'.join(f'variable "{key}" {{}}' for key in self.config))
        self.config['misspelled_setting'] = True
        self.write_config()
        with self.assertRaises(ValueError):
            self.deploy().plan('prod', 'foundation')
        self.assertEqual(self.fake.calls, [])

    def test_committed_environment_configs_declare_every_input(self):
        # load_config refuses a key the root does not declare; the committed files must pass it.
        for environment in ('prod', 'dev'):
            with self.subTest(environment=environment):
                Deployment(ROOT, {}, self.fake).load_config(environment)
        self.assertEqual(self.fake.calls, [])

    def test_prod_keeps_the_observability_flags_off(self):
        # 둘 다 켰다. 끄는 변경은 이 단언을 함께 고치는 별도 PR 이고, 끄는 plan 은
        # 삭제를 포함해 CI 가 거부하므로 local_inputs.py --teardown 경로로 한다.
        deployment = Deployment(ROOT, {}, self.fake)
        deployment.load_config('prod')
        self.assertIs(deployment.config['enable_datadog_privatelink'], True)
        self.assertIs(deployment.config['enable_observability_pipeline'], True)

    def test_apply_command_failure_does_not_publish_handoff(self):
        target = self.plan_for_apply()
        self.fake.fail = 'apply'
        with self.assertRaises(ValueError):
            self.deploy(target, now=1100).apply('prod', '123', '1')
        self.assertFalse((target / 'build/deploy/outputs.json').exists())

    def test_failed_terraform_diagnostics_are_private_and_never_publish_manifest(self):
        for operation in ('init', 'plan', 'apply'):
            with self.subTest(operation=operation):
                self.fake = FakeCommands()
                self.env = dict(ENV)
                target = self.root / operation
                self.make_checkout(target)
                if operation == 'apply':
                    self.deploy(target).plan('prod', 'foundation')
                    target = self.root / 'apply-fresh'
                    self.make_checkout(target)
                    self.env['GITHUB_RUN_ID'] = '456'
                failure = subprocess.CalledProcessError(23, ['terraform', operation],
                    output='SENSITIVE-STDOUT-SENTINEL', stderr='SENSITIVE-STDERR-SENTINEL')
                def command(argv, cwd=None):
                    if argv[0] == 'terraform' and argv[2] == operation:
                        with patch('scripts.deploy.subprocess.run', side_effect=failure):
                            return run_command(argv, cwd)
                    return self.fake(argv, cwd)
                deployment = Deployment(target, self.env, command, now=lambda: 1100)
                stdout, stderr = io.StringIO(), io.StringIO()
                with redirect_stdout(stdout), redirect_stderr(stderr), self.assertRaises(DeploymentError) as caught:
                    if operation == 'apply':
                        deployment.apply('prod', '123', '1')
                    else:
                        deployment.plan('prod', 'foundation')
                current = f"pipeline/prod/{self.env['GITHUB_RUN_ID']}/1/"
                logs = {key: body for key, body in self.fake.store.items() if key.startswith(current + 'failure-logs/')}
                self.assertEqual(len(logs), 1, 'failed commands must leave a private diagnostic log')
                log_key, body = next(iter(logs.items()))
                self.assertIn(b'SENSITIVE-STDOUT-SENTINEL', body)
                self.assertIn(b'SENSITIVE-STDERR-SENTINEL', body)
                console = stdout.getvalue() + stderr.getvalue()
                self.assertNotIn('SENSITIVE-', console)
                self.assertIn(f's3://private-state-bucket/{log_key}', console)
                self.assertEqual(caught.exception.returncode, 23)
                self.assertIs(caught.exception.__cause__, failure)
                self.assertNotIn(current + 'manifest.json', self.fake.store)

    def test_diagnostics_upload_failure_keeps_original_error_and_local_fallback(self):
        for executable, operation in [('terraform', 'plan'), ('aws', 'get-caller-identity')]:
            with self.subTest(executable=executable):
                target = self.root / executable
                self.make_checkout(target)
                self.fake = FakeCommands()
                original = subprocess.CalledProcessError(23, [executable, operation],
                    output='SENSITIVE-ORIGINAL-OUT', stderr='SENSITIVE-ORIGINAL-ERROR')
                upload_error = subprocess.CalledProcessError(99, ['aws', 's3api', 'put-object'],
                    stderr='SENSITIVE-UPLOAD-ERROR')
                attempts = []
                def command(argv, cwd=None):
                    if argv[:3] == ['aws', 's3api', 'put-object']:
                        attempts.append(argv)
                        with patch('scripts.deploy.subprocess.run', side_effect=upload_error):
                            return run_command(argv, cwd)
                    if argv[0] == executable and argv[2] == operation:
                        with patch('scripts.deploy.subprocess.run', side_effect=original):
                            return run_command(argv, cwd)
                    return self.fake(argv, cwd)
                deployment = Deployment(target, self.env, command, now=lambda: 1100)
                stdout, stderr = io.StringIO(), io.StringIO()
                with redirect_stdout(stdout), redirect_stderr(stderr), self.assertRaises(DeploymentError) as caught:
                    deployment.plan('prod', 'foundation')
                self.assertEqual(getattr(caught.exception, 'returncode', None), 23)
                self.assertIs(caught.exception.__cause__, original)
                self.assertEqual(len(attempts), 1, 'diagnostic upload must not recurse')
                local_logs = list((target / 'build/deploy/failure-logs').glob('*.log'))
                self.assertEqual(len(local_logs), 1)
                self.assertIn('SENSITIVE-ORIGINAL-ERROR', local_logs[0].read_text())
                console = stdout.getvalue() + stderr.getvalue()
                self.assertNotIn('SENSITIVE-', console)
                self.assertIn(str(local_logs[0]), console)
                self.assertEqual(self.fake.store, {})

    def test_wrong_alb_account_region_and_type_fail_without_plan(self):
        self.existing('delivery')
        for arn in [ALB.replace(ACCOUNT, '999999999999'), ALB.replace(REGION, 'us-west-2'),
                    ALB.replace('/app/', '/net/')]:
            with self.subTest(arn=arn), self.assertRaises(ValueError):
                self.deploy().plan('prod', 'edge', alb_arn=arn)
        self.assertFalse(any('plan' in c for c in self.fake.calls))

    def test_mismatched_environment_and_stage_override_fail_before_calls(self):
        for changes in [{'environment': 'dev'}, {'enable_cloudfront': False}]:
            with self.subTest(changes=changes):
                original = dict(self.config)
                self.config.update(changes)
                self.write_config()
                with self.assertRaises(ValueError):
                    self.deploy().plan('prod', 'foundation')
                self.assertEqual(self.fake.calls, [])
                self.config = original

    def test_wrong_account_stops_before_backend(self):
        self.fake.account = '999999999999'
        with self.assertRaises(ValueError):
            self.deploy().plan('prod', 'foundation')
        self.assertFalse((self.root / 'environments/prod/00-backend.tf').exists())

    def test_local_state_backend_and_variable_files_are_rejected(self):
        for name in ['terraform.tfstate', '00-backend.tf', '.terraform', 'terraform.tfvars', 'custom.auto.tfvars.json']:
            with self.subTest(name=name):
                file = self.root / 'environments/prod' / name
                file.touch()
                with self.assertRaises(ValueError):
                    self.deploy().plan('prod', 'foundation')
                file.unlink()
        self.assertEqual(self.fake.calls, [])

    def test_state_transport_error_is_not_empty_foundation(self):
        self.fake.fail = 'list-objects-v2'
        with self.assertRaises(DeploymentError):
            self.deploy().plan('prod', 'foundation')
        self.assertFalse(any('plan' in call for call in self.fake.calls))

    def test_later_phase_requires_foundation_and_cannot_regress(self):
        with self.assertRaises(ValueError):
            self.deploy().plan('prod', 'cluster')
        self.existing('cluster')
        with self.assertRaises(ValueError):
            self.deploy().plan('prod', 'foundation')

    def test_wrong_state_contract_or_cluster_identifier_fails(self):
        for output_key, value in [('deployment_contract', {'environment': 'dev'}), ('argocd_cluster_arn', 'wrong-cluster')]:
            self.existing()
            self.fake.state['outputs'][output_key]['value'] = value
            with self.subTest(key=output_key), self.assertRaises(ValueError):
                self.deploy().plan('prod', 'cluster')

    def test_cluster_readiness_oidc_capability_connection_and_alb_fail_closed(self):
        cases = [
            ('cluster', lambda: self.fake.cluster.update(status='CREATING')),
            ('cluster', lambda: self.fake.cluster.update(resourcesVpcConfig={'vpcId': 'vpc-other'})),
            ('cluster', lambda: self.fake.cluster.update(identity={})),
            ('cluster', lambda: setattr(self.fake, 'fail', 'get-open-id-connect-provider')),
            ('delivery', lambda: self.fake.capability.update(status='CREATING')),
            ('delivery', lambda: self.fake.capability.update(type='OTHER')),
            ('delivery', lambda: self.fake.capability.update(roleArn='wrong')),
            ('delivery', lambda: setattr(self.fake, 'fail', 'describe-access-entry')),
            ('delivery', lambda: setattr(self.fake, 'connection_status', 'PENDING')),
            ('edge', lambda: self.fake.lb.update(Scheme='internet-facing')),
            ('edge', lambda: self.fake.lb.update(VpcId='vpc-other')),
            ('edge', lambda: self.fake.lb.update(State={'Code': 'provisioning'})),
        ]
        for stage, mutation in cases:
            with self.subTest(stage=stage, mutation=mutation):
                self.fake = FakeCommands()
                self.existing()
                mutation()
                with self.assertRaises(ValueError):
                    self.deploy().plan('prod', stage, alb_arn=ALB if stage == 'edge' else '')
                self.assertFalse(any('plan' in call for call in self.fake.calls))

    def test_delivery_plan_order_backend_variables_private_storage(self):
        self.existing('cluster')
        self.deploy().plan('prod', 'delivery')
        calls = self.fake.calls
        ops = [c[2] for c in calls if c[0] in ('aws', 'terraform')]
        self.assertLess(ops.index('get-connection'), ops.index('init'))
        self.assertLess(ops.index('init'), ops.index('plan'))
        init = next(c for c in calls if 'init' in c)
        self.assertIn('-reconfigure', init)
        self.assertIn('-lockfile=readonly', init)
        backend = (self.root / 'environments/prod/00-backend.tf').read_text()
        for value in ['prod/main/terraform.tfstate', 'private-state-bucket', 'use_lockfile = true', 'encrypt = true']:
            self.assertIn(value, backend)
        values = json.loads((self.root / 'build/deploy/variables.tfvars.json').read_text())
        self.assertTrue(values['enable_karpenter'])
        self.assertTrue(values['enable_argocd_cluster_access'])
        self.assertTrue(values['enable_access_logs'])
        self.assertFalse(values['enable_cloudfront'])
        self.assertEqual(set(self.fake.store), {
            'pipeline/prod/123/1/plan.tfplan', 'pipeline/prod/123/1/review.txt', 'pipeline/prod/123/1/manifest.json'})
        capability = next(c for c in calls if 'describe-capability' in c)
        self.assertIn('--cluster-name', capability)
        self.assertIn('--capability-name', capability)

    def test_edge_keeps_existing_alb(self):
        self.existing('edge')
        self.deploy().plan('prod', 'edge')
        values = json.loads((self.root / 'build/deploy/variables.tfvars.json').read_text())
        self.assertEqual(values['alb_arn'], ALB)

    def test_the_broker_named_log_group_is_planned_without_a_config_change(self):
        """Amazon MQ names the group after the broker, so CI reads it instead of a committed value."""
        self.existing('foundation')
        self.fake.state['outputs']['mq_general_log_group'] = {'value': MQ_LOG}
        self.fake.log_groups = [MQ_LOG]
        self.deploy().plan('prod', 'foundation')
        values = json.loads((self.root / 'build/deploy/variables.tfvars.json').read_text())
        self.assertEqual(values['mq_log_group_name'], MQ_LOG)

    def test_an_unwritten_log_group_is_not_imported(self):
        self.existing('foundation')
        self.fake.state['outputs']['mq_general_log_group'] = {'value': MQ_LOG}
        self.deploy().plan('prod', 'foundation')
        values = json.loads((self.root / 'build/deploy/variables.tfvars.json').read_text())
        self.assertEqual(values['mq_log_group_name'], '')

    def test_an_empty_state_is_not_asked_about_log_groups(self):
        self.existing('foundation')
        self.deploy().plan('prod', 'foundation')
        self.assertFalse(any('describe-log-groups' in call for call in self.fake.calls))

    def test_a_recorded_import_outlives_a_listing_that_misses_the_group(self):
        self.existing('cluster')
        self.fake.state['outputs']['deployment_contract']['value']['mq_log_group_name'] = MQ_LOG
        self.fake.state['outputs']['mq_general_log_group'] = {'value': MQ_LOG}
        self.deploy().plan('prod', 'cluster')
        values = json.loads((self.root / 'build/deploy/variables.tfvars.json').read_text())
        self.assertEqual(values['mq_log_group_name'], MQ_LOG)
        self.assertFalse(any('describe-log-groups' in call for call in self.fake.calls))

    def test_a_replaced_broker_says_how_to_release_the_stale_group(self):
        self.existing('cluster')
        self.fake.state['outputs']['deployment_contract']['value']['mq_log_group_name'] = MQ_LOG
        self.fake.state['outputs']['mq_general_log_group'] = {'value': '/aws/amazonmq/broker/b-5678/general'}
        with self.assertRaises(DeploymentError) as caught:
            self.deploy().plan('prod', 'cluster')
        self.assertIn('broker was replaced', str(caught.exception))
        self.assertIn('remove module.data.aws_cloudwatch_log_group.mq_general[0] from state',
                      str(caught.exception))

    def test_a_contract_entry_that_is_not_a_name_is_refused(self):
        for value in (False, 0, [], None):
            with self.subTest(value=value):
                self.existing('cluster')
                self.fake.state['outputs']['deployment_contract']['value']['mq_log_group_name'] = value
                with self.assertRaises(DeploymentError) as caught:
                    self.deploy().plan('prod', 'cluster')
                self.assertIn('Invalid MQ log group name in state', str(caught.exception))

    def test_an_approved_plan_is_applied_without_a_new_log_group_lookup(self):
        target = self.plan_for_apply()
        self.existing()
        self.fake.state['outputs']['mq_general_log_group'] = {'value': MQ_LOG}
        self.deploy(target, now=1100).apply('prod', '123', '1')
        self.assertFalse(any('describe-log-groups' in call for call in self.fake.calls))

    def test_the_shipped_configuration_leaves_the_owned_variables_out(self):
        for environment in ('prod', 'dev'):
            with self.subTest(environment=environment):
                shipped = json.loads((Path(__file__).resolve().parents[1] / 'deployment'
                                      / f'{environment}.json').read_text(encoding='utf-8'))
                self.assertFalse(set(shipped).intersection(CONTROLLED_VARIABLES))

    def test_configuration_cannot_name_the_mq_log_group(self):
        self.config['mq_log_group_name'] = MQ_LOG
        self.write_config()
        with self.assertRaises(DeploymentError) as caught:
            self.deploy().plan('prod', 'foundation')
        self.assertIn('mq_log_group_name', str(caught.exception))
        self.assertIn('Delete these keys', str(caught.exception))

    def test_manifest_cannot_add_an_import_the_plan_never_had(self):
        target = self.plan_for_apply()
        self.existing()
        key = 'pipeline/prod/123/1/manifest.json'
        manifest = json.loads(self.fake.store[key])
        manifest['variables']['mq_log_group_name'] = MQ_LOG
        self.fake.store[key] = json.dumps(manifest).encode()
        # The manifest describes itself, so the saved binary is what refuses the swap.
        with self.assertRaises(ValueError) as caught:
            self.deploy(target, now=1100).apply('prod', '123', '1')
        self.assertIn('Saved binary variables do not match', str(caught.exception))
        self.assertFalse(any('apply' in call for call in self.fake.calls))

    def test_failed_terraform_and_destructive_plans_are_not_saved(self):
        for operation in ['init', 'plan', 'show', 'delete']:
            with self.subTest(operation=operation):
                temp = self.root / operation
                self.make_checkout(temp)
                self.fake = FakeCommands()
                if operation == 'delete':
                    self.fake.plan_json['resource_changes'][0]['change']['actions'] = ['create', 'delete']
                else:
                    self.fake.fail = operation
                with self.assertRaises(ValueError):
                    self.deploy(temp).plan('prod', 'foundation')
                self.assertEqual(self.fake.store, {})

    def test_apply_uses_saved_binary_and_writes_handoff_context(self):
        target = self.plan_for_apply()
        self.fake.calls.clear()
        self.deploy(target, now=1100).apply('prod', '123', '1')
        terraform_calls = [c for c in self.fake.calls if c[0] == 'terraform']
        self.assertFalse(any('plan' in c for c in terraform_calls))
        apply = next(c for c in terraform_calls if 'apply' in c)
        self.assertEqual(Path(apply[-1]).read_bytes(), b'saved binary')
        context = json.loads((target / 'build/deploy/context.json').read_text())
        self.assertEqual(context, dict(environment='prod', stage='foundation', account_id=ACCOUNT,
                                       region=REGION, cluster_name=CLUSTER, project_name='emr-platform',
                                       source_sha='a' * 40, plan_run_id='123'))
        self.assertTrue((target / 'build/deploy/outputs.json').is_file())

    def test_untrusted_plan_run_is_rejected_without_apply(self):
        target = self.plan_for_apply()
        for field, value in [('repository', {'full_name': 'other/repo'}), ('path', '.github/workflows/other.yml'),
                             ('event', 'push'), ('head_branch', 'feature'), ('head_sha', 'b' * 40),
                             ('run_attempt', 2), ('status', 'in_progress'), ('conclusion', 'failure')]:
            with self.subTest(field=field):
                original = copy.deepcopy(self.fake.run)
                self.fake.run[field] = value
                with self.assertRaises(ValueError):
                    self.deploy(target, now=1100).apply('prod', '123', '1')
                self.fake.run = original
        self.assertFalse(any('apply' in c for c in self.fake.calls))

    def test_wrong_manifest_binding_expiry_and_tampered_files_are_rejected(self):
        target = self.plan_for_apply()
        key = 'pipeline/prod/123/1/manifest.json'
        original = self.fake.store[key]
        for field, value in [('environment', 'dev'), ('backend', {}), ('account_id', '999999999999'),
                             ('source_sha', 'b' * 40), ('plan_run_id', '456'), ('plan_run_attempt', '2'),
                             ('mode', 'apply'), ('expires_at', 999)]:
            with self.subTest(field=field):
                manifest = json.loads(original)
                manifest[field] = value
                self.fake.store[key] = json.dumps(manifest).encode()
                with self.assertRaises(ValueError):
                    self.deploy(target, now=1100).apply('prod', '123', '1')
        self.fake.store[key] = original
        with self.assertRaises(ValueError):
            self.deploy(target, now=90000).apply('prod', '123', '1')
        self.fake.store['pipeline/prod/123/1/plan.tfplan'] = b'tampered'
        with self.assertRaises(ValueError):
            self.deploy(target, now=1100).apply('prod', '123', '1')
        self.assertFalse(any('apply' in c for c in self.fake.calls))

    def test_manifest_cannot_relabel_the_stage_in_saved_binary(self):
        target = self.plan_for_apply()
        self.existing()
        key = 'pipeline/prod/123/1/manifest.json'
        manifest = json.loads(self.fake.store[key])
        manifest['stage'] = 'cluster'
        manifest['variables']['enable_karpenter'] = True
        manifest['variables']['enable_bastion_cluster_access'] = True
        self.fake.store[key] = json.dumps(manifest).encode()
        with self.assertRaises(ValueError):
            self.deploy(target, now=1100).apply('prod', '123', '1')
        self.assertFalse(any('apply' in c for c in self.fake.calls))

    def test_plan_expiring_during_readiness_is_not_applied(self):
        target = self.plan_for_apply()
        clock = [1100]
        def advancing_command(argv, cwd=None):
            result = self.fake(argv, cwd)
            if 'init' in argv:
                clock[0] = 90000
            return result
        deployment = Deployment(target, self.env, advancing_command, now=lambda: clock[0])
        with self.assertRaises(ValueError):
            deployment.apply('prod', '123', '1')
        self.assertFalse(any('apply' in c for c in self.fake.calls))

    def test_apply_rechecks_readiness_and_failure_produces_no_outputs(self):
        self.existing('cluster')
        target = self.plan_for_apply('delivery')
        self.fake.capability['status'] = 'DELETING'
        with self.assertRaises(ValueError):
            self.deploy(target, now=1100).apply('prod', '123', '1')
        self.assertFalse((target / 'build/deploy/outputs.json').exists())

    def test_missing_plan_run_attempt_cannot_be_replayed(self):
        target = self.plan_for_apply()
        self.fake.run['run_attempt'] = 2
        with self.assertRaises(ValueError):
            self.deploy(target).apply('prod', '123', '2')


if __name__ == '__main__':
    unittest.main()
