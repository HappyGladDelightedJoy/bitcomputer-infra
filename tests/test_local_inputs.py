"""Local deployment inputs. Only AWS, Terraform, git and eksctl process boundaries are fake."""
import io
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import local_inputs  # noqa: E402
from deploy import CommandFailure, Deployment, DeploymentError  # noqa: E402
import test_deploy  # noqa: E402
from test_deploy import ACCOUNT, ALB, CLUSTER, ENV, REGION  # noqa: E402

MQ_LOG = '/aws/amazonmq/broker/b-1234/general'
OLD_MQ_LOG = '/aws/amazonmq/broker/b-old/general'
OTHER_ALB = f'arn:aws:elasticloadbalancing:{REGION}:{ACCOUNT}:loadbalancer/app/other/456'
SHA = 'b' * 40


def state(stage):
    values = test_deploy.outputs(stage)
    values['mq_general_log_group'] = {'value': MQ_LOG}
    return values


class FakeCommands(test_deploy.FakeCommands):
    def __init__(self):
        super().__init__()
        self.terraform_outputs = state('foundation')
        self.log_groups = []  # the broker has not written its general log group yet
        self.lbs = [dict(self.lb), dict(self.lb, LoadBalancerArn=OTHER_ALB)]
        self.tags = {ALB: [{'Key': 'elbv2.k8s.aws/cluster', 'Value': CLUSTER}],
                     OTHER_ALB: [{'Key': 'elbv2.k8s.aws/cluster', 'Value': 'emr-platform-dev'}]}
        self.dirty = ''
        self.expired = False

    def __call__(self, argv, cwd=None):
        if argv[0] == 'git':
            self.calls.append(list(argv))
            if argv[1] == 'rev-parse':
                return SHA + '\n'
            lines = self.dirty.splitlines(keepends=True)
            if '--untracked-files=no' in argv:
                lines = [line for line in lines if not line.startswith('??')]
            return ''.join(lines)
        if argv[0] == 'eksctl':
            self.calls.append(list(argv))
            return ''
        if argv[0] == 'terraform' and argv[2] == 'output':
            self.calls.append(list(argv))
            return json.dumps(self.terraform_outputs)
        if argv[0] == 'aws':
            operation = argv[2]
            if operation == 'get-caller-identity' and self.expired:
                self.calls.append(list(argv))
                raise CommandFailure('aws', 255, stderr='session expired')
            if operation == 'describe-load-balancers':
                self.calls.append(list(argv))
                if '--load-balancer-arns' in argv:
                    wanted = argv[argv.index('--load-balancer-arns') + 1]
                    return json.dumps({'LoadBalancers': [lb for lb in self.lbs if lb['LoadBalancerArn'] == wanted]})
                return json.dumps({'LoadBalancers': self.lbs})
            if operation == 'describe-tags':
                self.calls.append(list(argv))
                arns = argv[argv.index('--resource-arns') + 1:]
                arns = arns[:next((i for i, a in enumerate(arns) if a.startswith('--')), len(arns))]
                return json.dumps({'TagDescriptions': [{'ResourceArn': arn, 'Tags': self.tags.get(arn, [])}
                                                       for arn in arns]})
            if operation == 'describe-log-groups':
                self.calls.append(list(argv))
                return json.dumps({'logGroups': [{'logGroupName': name} for name in self.log_groups]})
        return super().__call__(argv, cwd)

    def operations(self):
        return [call[2] if call[0] == 'aws' else call[0] for call in self.calls]


class Base(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        (self.root / 'environments/prod/.terraform').mkdir(parents=True)
        # What terraform init writes once 00-backend.tf is in place.
        (self.root / 'environments/prod/.terraform/terraform.tfstate').write_text(
            json.dumps({'version': 3, 'backend': {'type': 's3', 'config': {}}}), encoding='utf-8')
        (self.root / 'deployment').mkdir()
        self.config = dict(environment='prod', region=REGION, cluster_name=CLUSTER, project_name='emr-platform',
                           vpc_cidr='10.0.0.0/16',
                           private_app_subnet_cidrs=['10.0.10.0/24', '10.0.11.0/24', '10.0.12.0/24'],
                           private_data_subnet_cidrs=['10.0.20.0/24', '10.0.21.0/24', '10.0.22.0/24'])
        self.write_config()
        self.fake = FakeCommands()
        self.inputs = local_inputs.LocalInputs(self.root, command=self.fake, now=lambda: 1000, out=io.StringIO())

    def write_config(self):
        (self.root / 'deployment/prod.json').write_text(json.dumps(self.config), encoding='utf-8')

    def written(self):
        return json.loads(self.target().read_text(encoding='utf-8'))

    def target(self):
        return self.root / 'environments/prod/terraform.tfvars.json'


class TfvarsTests(Base):
    def test_cluster_flags_come_from_the_shared_stage_contract(self):
        self.inputs.tfvars('prod', 'cluster')
        values = self.written()
        self.assertEqual((values['enable_karpenter'], values['enable_bastion_cluster_access'],
                          values['enable_argocd_cluster_access'], values['enable_cloudfront']),
                         (True, True, False, False))
        self.assertEqual(values['eks_cluster_name'], CLUSTER)
        self.assertNotIn('cluster_name', values)
        self.assertEqual(values['vpc_cidr'], '10.0.0.0/16')
        self.assertIn('describe-cluster', self.fake.operations())

    def test_the_file_matches_what_ci_would_plan_with(self):
        self.inputs.tfvars('prod', 'cluster')
        ci = Deployment(self.root, dict(ENV), self.fake)
        ci.load_config('prod')
        self.assertEqual(self.written(), ci.terraform_variables(
            local_inputs.stage_variables('cluster', None, '')))

    def test_observability_flags_come_from_the_config_not_the_stage(self):
        self.config.update(enable_datadog_privatelink=True, enable_observability_pipeline=True)
        self.write_config()
        self.inputs.tfvars('prod', 'foundation')
        values = self.written()
        self.assertIs(values['enable_datadog_privatelink'], True)
        self.assertIs(values['enable_observability_pipeline'], True)
        self.assertIs(values['enable_karpenter'], False)

    def test_sanitized_edge_logs_are_forced_off_below_edge(self):
        # deployment/prod.json 이 켜 둔 뒤로는 모든 단계에서 계속 true 로 남는다(옵트인이라
        # 단계가 내려가도 스스로 꺼지지 않는다). edge 밑에서는 variables.tf 의 유효성 검사
        # (enable_observability_pipeline && enable_cloudfront)를 어겨 plan 이 통째로 실패한다.
        self.config.update(enable_observability_pipeline=True, enable_sanitized_edge_logs=True)
        self.write_config()
        for stage in ('foundation', 'cluster', 'delivery'):
            with self.subTest(stage=stage):
                self.inputs.tfvars('prod', stage)
                self.assertIs(self.written()['enable_sanitized_edge_logs'], False)

    def test_the_file_is_utf8_without_a_byte_order_mark(self):
        self.inputs.tfvars('prod', 'foundation')
        raw = (self.root / 'environments/prod/terraform.tfvars.json').read_bytes()
        self.assertFalse(raw.startswith(b'\xef\xbb\xbf') or raw.startswith(b'\xff\xfe'))

    def test_a_hand_edited_tfvars_is_refused_before_any_call(self):
        (self.root / 'environments/prod/terraform.tfvars').write_text('enable_karpenter = true\n')
        with self.assertRaises(DeploymentError) as caught:
            self.inputs.tfvars('prod', 'cluster')
        self.assertIn('Delete terraform.tfvars in', str(caught.exception))
        self.assertEqual(self.fake.calls, [])

    def test_auto_loaded_variable_files_are_refused_before_any_call(self):
        tfroot = self.root / 'environments/prod'
        (tfroot / 'terraform.tfvars.json').write_text('{}\n', encoding='utf-8')
        (tfroot / 'karpenter.auto.tfvars').write_text('enable_karpenter = true\n', encoding='utf-8')
        (tfroot / 'edge.auto.tfvars.json').write_text('{"enable_cloudfront": true}\n', encoding='utf-8')
        with self.assertRaises(DeploymentError) as caught:
            self.inputs.tfvars('prod', 'cluster')
        # Both auto variants are named; the generated terraform.tfvars.json is not.
        self.assertIn('Delete edge.auto.tfvars.json, karpenter.auto.tfvars in', str(caught.exception))
        self.assertEqual(self.fake.calls, [])

    def test_an_uninitialised_root_is_refused_before_any_call(self):
        shutil.rmtree(self.root / 'environments/prod/.terraform')
        with self.assertRaises(DeploymentError) as caught:
            self.inputs.tfvars('prod', 'foundation')
        self.assertIn('terraform init', str(caught.exception))
        self.assertEqual(self.fake.calls, [])

    def test_a_root_initialised_without_the_s3_backend_is_refused_before_any_call(self):
        # validate.py runs init -backend=false: .terraform exists but records no backend.
        metadata = self.root / 'environments/prod/.terraform/terraform.tfstate'
        metadata.unlink()
        with self.assertRaises(DeploymentError) as caught:
            self.inputs.tfvars('prod', 'foundation')
        self.assertIn('Copy 00-backend.tf.example to 00-backend.tf', str(caught.exception))
        self.assertIn('terraform init', str(caught.exception))
        metadata.write_text(json.dumps({'version': 3, 'backend': {'type': 'local'}}), encoding='utf-8')
        with self.assertRaises(DeploymentError):
            self.inputs.tfvars('prod', 'foundation')
        self.assertEqual(self.fake.calls, [])

    def test_expired_credentials_say_how_to_recover(self):
        self.fake.expired = True
        with self.assertRaises(DeploymentError) as caught:
            self.inputs.tfvars('prod', 'foundation')
        self.assertIn('aws login', str(caught.exception))

    def test_a_later_stage_is_refused_when_the_cluster_is_not_ready(self):
        self.fake.cluster['status'] = 'CREATING'
        with self.assertRaises(DeploymentError):
            self.inputs.tfvars('prod', 'cluster')
        self.assertFalse((self.root / 'environments/prod/terraform.tfvars.json').exists())

    def test_delivery_is_refused_until_codeconnections_is_available(self):
        self.fake.terraform_outputs = state('cluster')
        self.fake.connection_status = 'PENDING'
        with self.assertRaises(DeploymentError) as caught:
            self.inputs.tfvars('prod', 'delivery')
        self.assertIn('AVAILABLE', str(caught.exception))

    def test_edge_finds_the_alb_this_cluster_owns(self):
        self.fake.terraform_outputs = state('delivery')
        self.inputs.tfvars('prod', 'edge')
        self.assertEqual(self.written()['alb_arn'], ALB)
        self.assertTrue(self.written()['enable_cloudfront'])

    def test_edge_refuses_when_no_alb_carries_the_cluster_tag(self):
        self.fake.terraform_outputs = state('delivery')
        self.fake.tags[ALB] = []
        with self.assertRaises(DeploymentError) as caught:
            self.inputs.tfvars('prod', 'edge')
        self.assertIn('found 0', str(caught.exception))

    def test_edge_ignores_public_albs_and_other_vpcs(self):
        self.fake.terraform_outputs = state('delivery')
        self.fake.lbs = [dict(self.fake.lb, Scheme='internet-facing'), dict(self.fake.lb, VpcId='vpc-other')]
        with self.assertRaises(DeploymentError) as caught:
            self.inputs.tfvars('prod', 'edge')
        self.assertIn('No internal ALB', str(caught.exception))

    def test_an_explicit_alb_is_still_checked(self):
        self.fake.terraform_outputs = state('delivery')
        self.fake.lbs[0]['Scheme'] = 'internet-facing'
        with self.assertRaises(DeploymentError):
            self.inputs.tfvars('prod', 'edge', alb_arn=ALB)

    def test_a_created_mq_log_group_is_imported_without_editing_the_config(self):
        self.fake.log_groups = [MQ_LOG]
        self.inputs.tfvars('prod', 'foundation')
        self.assertEqual(self.written()['mq_log_group_name'], MQ_LOG)
        self.assertIn(MQ_LOG, self.inputs.out.getvalue())

    def test_the_mq_log_group_stays_empty_before_the_broker_writes_it(self):
        self.fake.log_groups = []
        self.inputs.tfvars('prod', 'foundation')
        self.assertEqual(self.written()['mq_log_group_name'], '')
        self.assertIn('run tfvars again', self.inputs.out.getvalue())

    def test_a_configured_mq_log_group_is_refused(self):
        for configured in (MQ_LOG, OLD_MQ_LOG, ''):
            with self.subTest(configured=configured):
                self.config['mq_log_group_name'] = configured
                self.write_config()
                with self.assertRaises(DeploymentError) as caught:
                    self.inputs.tfvars('prod', 'foundation')
                self.assertIn('mq_log_group_name', str(caught.exception))
                self.assertIn('deployment/prod.json', str(caught.exception))
                self.assertFalse(self.target().exists())

    def test_the_recorded_import_outlives_a_listing_that_misses_the_group(self):
        self.fake.terraform_outputs = state('cluster')
        self.fake.terraform_outputs['deployment_contract']['value']['mq_log_group_name'] = MQ_LOG
        self.fake.log_groups = []
        self.inputs.tfvars('prod', 'cluster')
        self.assertEqual(self.written()['mq_log_group_name'], MQ_LOG)
        self.assertNotIn('describe-log-groups', self.fake.operations())
        self.assertIn('already imported', self.inputs.out.getvalue())

    def test_an_empty_state_is_not_asked_about_log_groups(self):
        self.fake.terraform_outputs = {}
        self.inputs.tfvars('prod', 'foundation')
        self.assertEqual(self.written()['mq_log_group_name'], '')
        self.assertNotIn('describe-log-groups', self.fake.operations())
        self.assertIn('no MQ broker in state yet', self.inputs.out.getvalue())

    def test_the_discovered_mq_log_group_is_what_ci_plans(self):
        self.fake.terraform_outputs = state('cluster')
        self.fake.log_groups = [MQ_LOG]
        self.inputs.tfvars('prod', 'cluster')
        ci = Deployment(self.root, dict(ENV), self.fake)
        ci.load_config('prod')
        self.assertEqual(self.written(), ci.terraform_variables(
            local_inputs.stage_variables('cluster', None, '', MQ_LOG)))
        self.assertEqual(self.written()['mq_log_group_name'], MQ_LOG)

    def test_stepping_back_a_stage_needs_teardown(self):
        self.fake.terraform_outputs = state('edge')
        with self.assertRaises(ValueError) as caught:
            self.inputs.tfvars('prod', 'delivery')
        self.assertIn('regress', str(caught.exception))

    def test_teardown_steps_flags_down_without_live_checks(self):
        self.fake.terraform_outputs = state('edge')
        self.inputs.tfvars('prod', 'delivery', teardown=True)
        values = self.written()
        self.assertFalse(values['enable_cloudfront'])
        self.assertTrue(values['enable_argocd_cluster_access'])
        self.assertEqual(values['alb_arn'], '')
        self.assertNotIn('describe-cluster', self.fake.operations())
        self.assertIn('TEARDOWN', self.inputs.out.getvalue())

    def test_teardown_below_edge_forces_sanitized_edge_logs_off(self):
        # 실제 사고: enable_sanitized_edge_logs 는 edge 에 이른 뒤 deployment/prod.json 에
        # 손으로 켜 둔 옵트인이다. --teardown 은 STAGE_FLAGS 만 내리므로 이 값을 그대로 두면
        # delivery/foundation 으로 내려가는 plan 이 variables.tf 유효성 검사에서 죽는다.
        self.config.update(enable_observability_pipeline=True, enable_sanitized_edge_logs=True)
        self.write_config()
        self.fake.terraform_outputs = state('edge')
        for stage in ('delivery', 'foundation'):
            with self.subTest(stage=stage):
                self.inputs.tfvars('prod', stage, teardown=True)
                self.assertIs(self.written()['enable_sanitized_edge_logs'], False)

    def test_teardown_keeps_the_import_state_recorded_and_asks_aws_nothing(self):
        self.fake.log_groups = [MQ_LOG]
        for recorded in (MQ_LOG, ''):
            with self.subTest(recorded=recorded):
                self.fake.terraform_outputs = state('edge')
                self.fake.terraform_outputs['deployment_contract']['value']['mq_log_group_name'] = recorded
                self.inputs.tfvars('prod', 'delivery', teardown=True)
                self.assertEqual(self.written()['mq_log_group_name'], recorded)
                self.assertNotIn('run tfvars again', self.inputs.out.getvalue())
        self.assertNotIn('describe-log-groups', self.fake.operations())

    def test_teardown_cannot_step_up_from_the_stage_in_state(self):
        self.fake.terraform_outputs = state('foundation')
        with self.assertRaises(DeploymentError) as caught:
            self.inputs.tfvars('prod', 'delivery', teardown=True)
        self.assertIn('state is at foundation', str(caught.exception))
        self.assertFalse(self.target().exists())

    def test_teardown_to_the_same_stage_is_allowed(self):
        # Re-running a teardown step after a failed apply lands on the stage already in state.
        self.fake.terraform_outputs = state('delivery')
        self.inputs.tfvars('prod', 'delivery', teardown=True)
        self.assertTrue(self.written()['enable_argocd_cluster_access'])

    def test_teardown_needs_applied_state(self):
        self.fake.terraform_outputs = {}
        with self.assertRaises(DeploymentError) as caught:
            self.inputs.tfvars('prod', 'foundation', teardown=True)
        self.assertIn('state is empty', str(caught.exception))
        self.assertFalse(self.target().exists())


class HandoffInputsTests(Base):
    def test_outputs_and_context_are_written_for_the_stage_in_state(self):
        self.fake.terraform_outputs = state('delivery')
        context = self.inputs.handoff_inputs('prod')
        build = self.root / 'build/deploy'
        self.assertEqual(json.loads((build / 'outputs.json').read_text(encoding='utf-8')), state('delivery'))
        self.assertEqual(json.loads((build / 'context.json').read_text(encoding='utf-8')), context)
        self.assertEqual(context, dict(environment='prod', project_name='emr-platform', region=REGION,
                                       cluster_name=CLUSTER, stage='delivery', account_id=ACCOUNT,
                                       source_sha=SHA, plan_run_id=None))

    def test_handoff_runs_while_the_import_is_still_pending(self):
        """The broker wrote its log group but the import apply has not run; the stage is still done."""
        self.fake.terraform_outputs = state('delivery')
        self.fake.log_groups = [MQ_LOG]
        context = self.inputs.handoff_inputs('prod')
        self.assertEqual(context['stage'], 'delivery')

    def test_the_context_passes_handoff_validation(self):
        import handoff
        self.fake.terraform_outputs = state('foundation')
        context = self.inputs.handoff_inputs('prod')
        self.assertEqual(set(context), handoff.CONTEXT_KEYS)

    def test_uncommitted_tracked_changes_are_refused(self):
        self.fake.dirty = ' M modules/40-platform/10-bastion.tf\n'
        with self.assertRaises(DeploymentError) as caught:
            self.inputs.handoff_inputs('prod')
        self.assertIn('uncommitted', str(caught.exception))
        self.assertFalse((self.root / 'build/deploy/context.json').exists())

    def test_untracked_files_are_refused(self):
        self.fake.dirty = '?? modules/x.tf\n'
        with self.assertRaises(DeploymentError) as caught:
            self.inputs.handoff_inputs('prod')
        self.assertIn('untracked files', str(caught.exception))
        status = [call for call in self.fake.calls if call[:2] == ['git', 'status']]
        self.assertEqual(len(status), 1)
        self.assertNotIn('--untracked-files=no', status[0])
        self.assertFalse((self.root / 'build/deploy/context.json').exists())

    def test_empty_state_is_refused(self):
        self.fake.terraform_outputs = {}
        with self.assertRaises(DeploymentError) as caught:
            self.inputs.handoff_inputs('prod')
        self.assertIn('apply foundation first', str(caught.exception))


CLUSTER_YAML = f'''apiVersion: eksctl.io/v1alpha5
kind: ClusterConfig
metadata:
  name: {CLUSTER}
  region: {REGION}
privateCluster:
  enabled: true
  skipEndpointCreation: true
vpc:
  subnets:
    private:
      ap-northeast-2a: {{id: subnet-a}}
      ap-northeast-2b: {{id: subnet-b}}
      ap-northeast-2c: {{id: subnet-c}}
'''


class ClusterConfigTests(Base):
    def check(self, text):
        path = self.root / 'build/handoff/cluster-prod.yaml'
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding='utf-8')
        self.inputs.check_cluster_config('prod')

    def test_a_rendered_config_is_checked_then_dry_run(self):
        self.check(CLUSTER_YAML)
        eksctl = [call for call in self.fake.calls if call[0] == 'eksctl']
        self.assertEqual(len(eksctl), 1)
        self.assertIn('--dry-run', eksctl[0])

    def refused(self, text, message):
        with self.assertRaises(DeploymentError) as caught:
            self.check(text)
        self.assertIn(message, str(caught.exception))
        self.assertEqual([call for call in self.fake.calls if call[0] == 'eksctl'], [])

    def test_leftover_replace_markers_are_refused(self):
        self.refused(CLUSTER_YAML.replace('subnet-a', 'REPLACE_ME'), 'REPLACE')

    def test_a_public_endpoint_is_refused(self):
        self.refused(CLUSTER_YAML.replace('  enabled: true', '  enabled: false'), 'privateCluster.enabled')

    def test_endpoint_creation_is_refused(self):
        self.refused(CLUSTER_YAML.replace('skipEndpointCreation: true', 'skipEndpointCreation: false'),
                     'skipEndpointCreation')

    def test_a_wrong_cluster_name_is_refused(self):
        self.refused(CLUSTER_YAML.replace(f'name: {CLUSTER}', 'name: emr-platform-dev'), 'metadata.name')

    def test_two_subnets_are_refused(self):
        self.refused(CLUSTER_YAML.replace('      ap-northeast-2c: {id: subnet-c}\n', ''), 'three private subnets')

    def test_a_relative_config_is_passed_to_eksctl_as_the_file_that_was_checked(self):
        outside = tempfile.TemporaryDirectory()
        self.addCleanup(outside.cleanup)
        checked = Path(outside.name).resolve() / 'cluster.yaml'
        checked.write_text(CLUSTER_YAML, encoding='utf-8')
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(outside.name)
        self.inputs.check_cluster_config('prod', 'cluster.yaml')
        eksctl = [call for call in self.fake.calls if call[0] == 'eksctl']
        self.assertEqual(len(eksctl), 1)
        given = Path(eksctl[0][eksctl[0].index('--config-file') + 1])
        self.assertTrue(given.is_absolute())
        self.assertEqual(given, checked)

    def test_a_missing_render_points_at_handoff(self):
        with self.assertRaises(DeploymentError) as caught:
            self.inputs.check_cluster_config('prod')
        self.assertIn('handoff.py', str(caught.exception))


class CliTests(Base):
    def test_an_alb_is_only_accepted_for_edge(self):
        code = local_inputs.main(['tfvars', '--environment', 'prod', '--stage', 'cluster', '--alb-arn', ALB],
                                 inputs=self.inputs)
        self.assertEqual(code, 1)
        self.assertEqual(self.fake.calls, [])

    def test_ci_still_refuses_a_generated_tfvars_file(self):
        self.inputs.tfvars('prod', 'foundation')
        shutil.rmtree(self.root / 'environments/prod/.terraform')
        with self.assertRaises(DeploymentError) as caught:
            Deployment(self.root, dict(ENV), self.fake).guard('prod')
        self.assertIn('fresh checkout', str(caught.exception))


if __name__ == '__main__':
    unittest.main()
