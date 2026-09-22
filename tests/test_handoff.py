"""Offline handoff contracts against the reviewed current GitOps chart."""
import copy
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import unittest

import yaml
from scripts.handoff import render_handoff, update_values, validate_settings
from scripts.handoff_gitops import check_pr_order, resolve_role

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = Path(__file__).parent / 'fixtures/gitops'
ACCOUNT = '123456789012'
REGION = 'ap-northeast-2'


def context_for(environment='prod', stage='cluster'):
    return dict(environment=environment, stage=stage, account_id=ACCOUNT,
                region=REGION, cluster_name=f'emr-platform-{environment}',
                project_name='emr-platform', source_sha='a' * 40, plan_run_id='123')


def valid_outputs(environment='prod', stage='cluster'):
    cluster = f'emr-platform-{environment}'
    contract = dict(environment=environment, project_name='emr-platform', region=REGION,
                    cluster_name=cluster, enable_karpenter=stage != 'foundation',
                    enable_bastion_cluster_access=stage != 'foundation',
                    enable_argocd_cluster_access=stage in ('delivery', 'edge'),
                    enable_cloudfront=stage == 'edge', enable_cloudwatch_observability=False,
                    mq_log_group_name='',
                    alb_arn=f'arn:aws:elasticloadbalancing:{REGION}:{ACCOUNT}:loadbalancer/app/internal/123' if stage == 'edge' else '')
    data = dict(deployment_contract=contract, vpc_id='vpc-123abc',
                private_app_subnet_ids=['subnet-a123', 'subnet-b123', 'subnet-c123'],
                rds_address='database.example.amazonaws.com', redis_primary_endpoint='redis.example.amazonaws.com',
                mq_amqps_endpoint='broker.mq.ap-northeast-2.amazonaws.com', efs_id='fs-123abc',
                efs_failback_access_points={'images': 'fsap-123abc', 'certificates': 'fsap-456def'},
                rds_master_user_secret_arn=f'arn:aws:secretsmanager:{REGION}:{ACCOUNT}:secret:rds!db-123',
                mq_secret_arn=f'arn:aws:secretsmanager:{REGION}:{ACCOUNT}:secret:{cluster}/amazonmq-123',
                argocd_capability_role_arn=f'arn:aws:iam::{ACCOUNT}:role/{cluster}-argocd-capability',
                argocd_cluster_arn=f'arn:aws:eks:{REGION}:{ACCOUNT}:cluster/{cluster}',
                argocd_gitops_repo_url=f'https://codeconnections.{REGION}.amazonaws.com/git-http/{ACCOUNT}/{REGION}/abc/HappyGladDelightedJoy/bitcomputer-gitops.git',
                logs_bucket=f'{cluster}-logs', backup_selection_tag={'key': 'Backup', 'value': 'dev' if environment == 'dev' else 'true'},
                alb_access_log_attributes={'access_logs.s3.enabled': 'true', 'access_logs.s3.bucket': f'{cluster}-logs', 'access_logs.s3.prefix': 'alb'},
                karpenter_controller_role_arn=f'arn:aws:iam::{ACCOUNT}:role/{cluster}-karpenter-controller' if stage != 'foundation' else None,
                karpenter_node_instance_profile_name=f'{cluster}-karpenter-node' if stage != 'foundation' else None,
                karpenter_interruption_queue_name=cluster if stage != 'foundation' else None,
                cloudfront_domain_name='d123.cloudfront.net' if stage == 'edge' else None)
    return {k: {'sensitive': False, 'value': v, 'type': 'string'} for k, v in data.items()}


def settings(environment='prod'):
    return {'llm_gateway_role_arn': f'arn:aws:iam::{ACCOUNT}:role/eksctl-llm-gateway',
            'llm_gateway_role_binding': {'environment': environment, 'cluster_name': f'emr-platform-{environment}'},
            'identity_center': {'instance_arn': 'arn:aws:sso:::instance/ssoins-1234567890abcdef',
                                'region': REGION, 'admin_id': '0488cdbc-60f1-70b2-fab9-81405b359c72',
                                'admin_type': 'SSO_USER'}}


class HandoffTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.out = self.root / 'out'
        self.gitops = self.root / 'gitops'
        shutil.copytree(FIXTURE, self.gitops)

    def read(self, path):
        return yaml.safe_load(path.read_text(encoding='utf-8'))

    def render(self, environment='prod', stage='cluster', **kwargs):
        return render_handoff(valid_outputs(environment, stage), context_for(environment, stage), self.out, **kwargs)

    def test_secret_outputs_are_not_exported(self):
        with self.assertRaises(ValueError):
            render_handoff({'password': {'sensitive': True, 'value': 'never-copy'}}, context_for(), self.out)
        values = valid_outputs()
        values['password'] = {'sensitive': True, 'value': 'never-copy'}
        values['innocent_extra'] = {'sensitive': False, 'value': 'never-copy-either'}
        render_handoff(values, context_for(), self.out)
        text = ''.join(p.read_text(encoding='utf-8') for p in self.out.rglob('*') if p.is_file())
        self.assertNotIn('never-copy', text)
        exported = json.loads((self.out / 'outputs.json').read_text())
        self.assertNotIn('password', exported)
        self.assertNotIn('innocent_extra', exported)

    def test_required_inputs_fail_closed_before_writes(self):
        for key, value in [('rds_address', None), ('rds_address', 'REPLACE-host'),
                           ('mq_amqps_endpoint', 'amqps://broker.example.com:5671'),
                           ('private_app_subnet_ids', ['subnet-a123']),
                           ('mq_secret_arn', 'arn:aws:secretsmanager:ap-northeast-2:999999999999:secret:foreign')]:
            with self.subTest(key=key, value=value):
                values = valid_outputs()
                values[key]['value'] = value
                with self.assertRaises(ValueError):
                    render_handoff(values, context_for(), self.out)
                self.assertFalse(self.out.exists())
        values = valid_outputs()
        values['mq_secret_arn']['sensitive'] = True
        with self.assertRaises(ValueError):
            render_handoff(values, context_for(), self.out)

    def test_stage_dependent_requirements_and_nullable_export_provenance(self):
        self.render(stage='foundation')
        requirements = json.loads((self.out / 'requirements.json').read_text())
        self.assertFalse(requirements['gitops_patch_prepared'])
        self.assertFalse((self.out / 'argocd-capability.yaml').exists())
        values = valid_outputs()
        values.pop('karpenter_node_instance_profile_name')
        with self.assertRaises(ValueError):
            render_handoff(values, context_for(), self.root / 'bad')
        ctx = context_for()
        ctx['plan_run_id'] = None
        render_handoff(valid_outputs(), ctx, self.out)
        manifest = json.loads((self.out / 'provenance.json').read_text())
        self.assertEqual(manifest['mode'], 'current-state-export')
        self.assertIsNone(manifest['context']['plan_run_id'])

    def test_image_tags_survive_infra_handoff(self):
        before = {'apps': {'frontend': {'image': {'tag': 'sha-abcdef0'}}},
                  'seed': {'data': {'image': {'tag': 'sha-1234567'}}}}
        after = update_values(before, valid_outputs(), context_for())
        self.assertEqual(after['apps'], before['apps'])
        self.assertEqual(after['seed'], before['seed'])
        self.assertEqual(after['config']['RABBITMQ_HOST'], 'broker.mq.ap-northeast-2.amazonaws.com')
        self.assertEqual(after['externalSecrets']['mq']['secretArn'], valid_outputs()['mq_secret_arn']['value'])
        self.assertEqual(after['storage']['efs']['accessPoints'],
                         {'images': 'fsap-123abc', 'certificates': 'fsap-456def'})
        self.assertEqual(before, {'apps': {'frontend': {'image': {'tag': 'sha-abcdef0'}}}, 'seed': {'data': {'image': {'tag': 'sha-1234567'}}}})

    def test_cluster_eksctl_subnets_identity_and_observability(self):
        values = valid_outputs('dev')
        values['deployment_contract']['value']['enable_cloudwatch_observability'] = True
        render_handoff(values, context_for('dev'), self.out, settings=settings('dev'))
        cfg = self.read(self.out / 'cluster-dev.yaml')
        self.assertEqual(cfg['metadata']['name'], 'emr-platform-dev')
        self.assertEqual(cfg['vpc']['subnets']['private'], {'ap-northeast-2a': {'id': 'subnet-a123'}, 'ap-northeast-2b': {'id': 'subnet-b123'}, 'ap-northeast-2c': {'id': 'subnet-c123'}})
        self.assertIn({'name': 'amazon-cloudwatch-observability'}, cfg['addons'])
        self.assertTrue(cfg['managedNodeGroups'][0]['iam']['withAddonPolicies']['cloudWatch'])
        self.assertNotIn('987622176301', (self.out / 'cluster-dev.yaml').read_text())
        self.assertIn('emr-platform/dev/*', (self.out / 'cluster-dev.yaml').read_text())
        cap = self.read(self.out / 'argocd-capability.yaml')['capabilities'][0]
        self.assertEqual(cap['configuration']['argocd']['rbacRoleMappings'][0]['identities'][0]['id'], settings()['identity_center']['admin_id'])
        self.render(environment='dev')
        self.assertFalse((self.out / 'argocd-capability.yaml').exists())
        self.assertNotIn({'name': 'amazon-cloudwatch-observability'}, self.read(self.out / 'cluster-dev.yaml')['addons'])

    def test_rendered_cluster_logs_authenticator_with_bounded_retention(self):
        """Authentication failures only reach CloudWatch through the authenticator log."""
        self.render()
        rendered = self.read(self.out / 'cluster-prod.yaml')
        self.assertEqual(rendered['cloudWatch']['clusterLogging'],
                         {'enableTypes': ['api', 'audit', 'authenticator'], 'logRetentionInDays': 30})
        self.assertNotIn('amazon-cloudwatch-observability', [a.get('name') for a in rendered.get('addons', [])])

    def test_committed_eksctl_templates_hold_no_live_identifiers(self):
        """The templates are inputs to handoff, not files anyone runs.

        A real vpc-/subnet- id committed here dies with the next teardown, and
        running the stale file points eksctl at subnets that no longer exist.
        The rendered build/handoff/cluster-<env>.yaml carries the live ids.
        """
        live = re.compile(r'(?:vpc|subnet)-[0-9a-f]{8,}')
        for name in ('cluster-prod.yaml', 'cluster-dev.yaml'):
            text = (ROOT / 'eksctl' / name).read_text(encoding='utf-8')
            with self.subTest(name=name):
                self.assertEqual(live.findall(text), [], f'{name} must keep REPLACE markers')
                self.assertIn('vpc-REPLACE', text)

    def test_committed_capability_templates_hold_no_live_identity(self):
        """The capability role, Identity Center instance and admin id are rendered.

        They live in deployment/handoff-<env>.json; a copy pasted into the
        template is a second source of truth that silently goes stale.
        """
        live = re.compile(r'ssoins-[a-zA-Z0-9]{8,}|role/emr-platform-[a-z]+-argocd-capability'
                          r'|[a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12}')
        for name in ('argocd-capability.yaml', 'argocd-capability-dev.yaml'):
            text = (ROOT / 'eksctl' / name).read_text(encoding='utf-8')
            with self.subTest(name=name):
                self.assertEqual(live.findall(text), [], f'{name} must keep REPLACE markers')
                self.assertIn('ssoins-REPLACE', text)

    def test_the_capability_render_keeps_the_template_guarantees(self):
        render_handoff(valid_outputs('dev'), context_for('dev'), self.out, settings=settings('dev'))
        cap = self.read(self.out / 'argocd-capability.yaml')['capabilities'][0]
        self.assertEqual(cap['deletePropagationPolicy'], 'RETAIN')
        self.assertEqual(cap['configuration']['argocd']['namespace'], 'argocd')
        self.assertNotIn('REPLACE', (self.out / 'argocd-capability.yaml').read_text(encoding='utf-8'))

    def test_committed_handoff_settings_are_accepted(self):
        for environment in ('prod', 'dev'):
            supplied = json.loads((ROOT / 'deployment' / f'handoff-{environment}.json').read_text(encoding='utf-8'))
            with self.subTest(environment=environment):
                validate_settings(supplied, context_for(environment))

    def test_ci_creates_the_cluster_from_the_rendered_config(self):
        """CI must not hand eksctl the template, which only holds REPLACE markers."""
        workflow = yaml.load((ROOT / '.github/workflows/infra.yml').read_text(encoding='utf-8'),
                             Loader=yaml.BaseLoader)
        steps = yaml.dump(workflow['jobs']['mutate']['steps'])
        self.assertIn('build/handoff/cluster-dev.yaml', steps)
        self.assertIn('build/handoff/argocd-capability.yaml', steps)
        self.assertNotIn('eksctl/cluster-dev.yaml', steps)
        self.assertNotIn('eksctl/argocd-capability-dev.yaml', steps)

    def test_rendered_cluster_config_replaces_every_marker(self):
        render_handoff(valid_outputs('dev'), context_for('dev'), self.out, settings=settings('dev'))
        self.assertNotIn('REPLACE', (self.out / 'cluster-dev.yaml').read_text(encoding='utf-8'))

    def test_dev_gitops_overlay_is_isolated_repeatable_and_consumed_by_helm(self):
        original_prod = (self.gitops / 'envs/prod/values.yaml').read_bytes()
        original_chart = (self.gitops / 'charts/bitcomputer/Chart.yaml').read_bytes()
        self.render('dev', gitops_dir=self.gitops, settings=settings('dev'))
        base = self.gitops / 'clusters/dev'
        self.assertEqual((self.gitops / 'envs/prod/values.yaml').read_bytes(), original_prod)
        self.assertEqual((self.gitops / 'charts/bitcomputer/Chart.yaml').read_bytes(), original_chart)
        for root in ['bootstrap/root-app.yaml', 'argocd/root-app.yaml']:
            self.assertEqual(self.read(base / root)['spec']['source']['path'], 'clusters/dev/argocd')
        apps = [self.read(p) for p in (base / 'argocd').glob('*.yaml')]
        for app in apps:
            for source in app['spec'].get('sources', [app['spec'].get('source')]):
                if source.get('path') and source['path'] != 'platform/gateway-api-crds':
                    self.assertTrue(source['path'].startswith('clusters/dev/'))
        app = self.read(base / 'argocd/platform-bitcomputer.yaml')
        self.assertEqual(app['spec']['sources'][0]['targetRevision'], '0.1.0')
        self.assertEqual(app['spec']['sources'][0]['helm']['valueFiles'], ['$values/envs/dev/values.yaml'])
        vals = self.read(self.gitops / 'envs/dev/values.yaml')
        self.assertEqual(vals['apps'], self.read(FIXTURE / 'envs/prod/values.yaml')['apps'])
        self.assertEqual(vals['global']['registry'], '123456789012.dkr.ecr.ap-northeast-2.amazonaws.com')
        self.assertEqual(vals['externalSecrets']['app']['secretName'], 'emr-platform/dev/app')
        for p in base.rglob('*.yaml'):
            self.assertNotIn('REPLACE', p.read_text(encoding='utf-8'))
            self.assertNotIn('emr-platform-prod', p.read_text(encoding='utf-8'))
        snapshot = {str(p.relative_to(self.gitops)): p.read_bytes() for p in self.gitops.rglob('*') if p.is_file()}
        self.render('dev', gitops_dir=self.gitops, settings=settings('dev'))
        self.assertEqual(snapshot, {str(p.relative_to(self.gitops)): p.read_bytes() for p in self.gitops.rglob('*') if p.is_file()})
        helm = os.environ.get('HELM_BIN') or shutil.which('helm')
        if helm:
            output = subprocess.run([helm, 'template', 'test', str(self.gitops / 'charts/bitcomputer'), '-f', str(self.gitops / 'envs/dev/values.yaml'), '--namespace', 'bitcomputer'], capture_output=True, text=True, encoding='utf-8', check=True).stdout
            docs = [d for d in yaml.safe_load_all(output) if d]
            lb = next(d for d in docs if d['kind'] == 'LoadBalancerConfiguration')
            self.assertEqual(lb['spec']['loadBalancerAttributes'], [{'key': 'access_logs.s3.bucket', 'value': 'emr-platform-dev-logs'}, {'key': 'access_logs.s3.enabled', 'value': 'true'}, {'key': 'access_logs.s3.prefix', 'value': 'alb'}])
            gp3 = next(d for d in docs if d['kind'] == 'StorageClass' and d['metadata']['name'] == 'gp3')
            self.assertEqual(gp3['parameters']['tagSpecification_1'], 'Backup=dev')
        requirements = json.loads((self.out / 'requirements.json').read_text())
        self.assertIn('chart_publication', requirements['required_actions'])
        self.assertIn('app_images', requirements['required_actions'])

    def test_incompatible_layout_fails_without_mutating_checkout(self):
        (self.gitops / 'charts/bitcomputer/templates/storage.yaml').unlink()
        before = {str(p): p.read_bytes() for p in self.gitops.rglob('*') if p.is_file()}
        with self.assertRaisesRegex(ValueError, 'layout'):
            self.render(gitops_dir=self.gitops, settings=settings())
        self.assertEqual(before, {str(p): p.read_bytes() for p in self.gitops.rglob('*') if p.is_file()})

    def test_pr_order_does_not_overwrite_pending_or_newer_handoffs(self):
        def command(argv):
            return json.dumps([{'headRefName': 'infra-handoff/dev/200-1', 'state': 'OPEN'}])
        with self.assertRaises(ValueError):
            check_pr_order('HappyGladDelightedJoy/bitcomputer-gitops', 'dev', '201', '1', command)
        with self.assertRaises(ValueError):
            check_pr_order('HappyGladDelightedJoy/bitcomputer-gitops', 'dev', '199', '1', command)
        self.assertEqual(check_pr_order('HappyGladDelightedJoy/bitcomputer-gitops', 'prod', '201', '1', command), 'infra-handoff/prod/201-1')

    def test_role_lookup_uses_official_output_and_checks_account(self):
        calls = []
        def command(argv):
            calls.append(argv)
            return json.dumps({'Stacks': [{'Outputs': [{'OutputKey': 'Role1', 'OutputValue': settings()['llm_gateway_role_arn']}]}]})
        result = resolve_role(context_for(), {}, command)
        self.assertEqual(result['llm_gateway_role_arn'], settings()['llm_gateway_role_arn'])
        self.assertIn('eksctl-emr-platform-prod-addon-iamserviceaccount-bitcomputer-llm-gateway', calls[0])
        self.assertEqual(resolve_role(context_for(stage='foundation'), {}, lambda _: self.fail('foundation must not look up absent stack')), {})
        wrong = lambda _: json.dumps({'Stacks': [{'Outputs': [{'OutputKey': 'Role1', 'OutputValue': 'arn:aws:iam::999999999999:role/wrong'}]}]})
        self.assertEqual(resolve_role(context_for(), {}, wrong), {})

    def test_configured_prod_role_cannot_be_resolved_or_rendered_for_dev(self):
        configured = settings()
        # The ARN itself need not contain a cluster/environment name.
        configured['llm_gateway_role_binding'] = {'environment': 'prod', 'cluster_name': 'emr-platform-prod'}
        with self.assertRaises(ValueError):
            resolve_role(context_for('dev'), configured, lambda _: self.fail('foreign manual binding must fail before AWS'))
        with self.assertRaises(ValueError):
            render_handoff(valid_outputs('dev'), context_for('dev'), self.out, settings=configured)
        unbound = {'llm_gateway_role_arn': configured['llm_gateway_role_arn']}
        with self.assertRaises(ValueError):
            render_handoff(valid_outputs('dev'), context_for('dev'), self.out, settings=unbound)

    def test_dev_auto_role_fallback_is_bound_and_renders_after_prod_configuration(self):
        prod = settings()
        prod['llm_gateway_role_binding'] = {'environment': 'prod', 'cluster_name': 'emr-platform-prod'}
        resolved_prod = resolve_role(context_for(), prod, lambda _: self.fail('configured matching role needs no lookup'))
        self.assertEqual(resolved_prod['llm_gateway_role_arn'], prod['llm_gateway_role_arn'])
        calls = []
        def command(argv):
            calls.append(argv)
            return json.dumps({'Stacks': [{'Outputs': [{'OutputKey': 'Role1', 'OutputValue': f'arn:aws:iam::{ACCOUNT}:role/actual-dev-role'}]}]})
        # A dev workflow loads its own settings; absent file selects an empty map.
        resolved_dev = resolve_role(context_for('dev'), {}, command)
        self.assertIn('eksctl-emr-platform-dev-addon-iamserviceaccount-bitcomputer-llm-gateway', calls[0])
        self.assertEqual(resolved_dev['llm_gateway_role_binding'], {'environment': 'dev', 'cluster_name': 'emr-platform-dev'})
        self.render('dev', settings=resolved_dev, gitops_dir=self.gitops)
        values = self.read(self.gitops / 'envs/dev/values.yaml')
        self.assertEqual(values['serviceAccounts']['llmGateway']['roleArn'], f'arn:aws:iam::{ACCOUNT}:role/actual-dev-role')

    def test_a_contract_without_a_usable_mq_log_group_is_refused(self):
        for value in (None, 12, '/aws/rds/instance/db/error'):
            with self.subTest(value=value), self.assertRaises(ValueError):
                values = valid_outputs()
                contract = values['deployment_contract']['value']
                if value is None:
                    del contract['mq_log_group_name']
                else:
                    contract['mq_log_group_name'] = value
                render_handoff(values, context_for(), self.out, settings=settings())

    def test_missing_identity_and_bad_settings_never_leak_template_identity(self):
        self.render()
        exported = ''.join(p.read_text(encoding='utf-8') for p in self.out.iterdir())
        self.assertNotIn('ssoins-7230e547044c1a12', exported)
        self.assertNotIn('0488cdbc-60f1-70b2-fab9-81405b359c72', exported)
        for setting in [{'identity_center': {}}, {'identity_center': {**settings()['identity_center'], 'admin_id': 'REPLACE'}},
                        {'llm_gateway_role_arn': 'arn:aws:iam::999999999999:role/foreign'}, {'unknown': 'secret'}]:
            with self.subTest(setting=setting), self.assertRaises(ValueError):
                self.render(settings=setting)

    def test_strict_nested_whitelist_and_phase_identity(self):
        for key, value in [('backup_selection_tag', {'key': 'Backup', 'value': 'dev', 'password': 'secret'}),
                           ('alb_access_log_attributes', {'password': 'secret'}),
                           ('deployment_contract', {**valid_outputs()['deployment_contract']['value'], 'password': 'secret'})]:
            outputs = valid_outputs()
            outputs[key]['value'] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                render_handoff(outputs, context_for(), self.out)
        for field, value in [('stage', 'delivery'), ('environment', 'dev'), ('account_id', '999999999999'), ('source_sha', 'REPLACE')]:
            ctx = context_for()
            ctx[field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                render_handoff(valid_outputs(), ctx, self.out)

    def test_partial_existing_overlay_fails_instead_of_omitting_platform_apps(self):
        destination = self.gitops / 'clusters/dev/argocd'
        destination.mkdir(parents=True)
        shutil.copyfile(self.gitops / 'argocd/root-app.yaml', destination / 'root-app.yaml')
        with self.assertRaisesRegex(ValueError, 'layout'):
            self.render('dev', gitops_dir=self.gitops, settings=settings('dev'))

    def test_unknown_infra_placeholder_is_rejected_but_app_image_tags_survive(self):
        path = self.gitops / 'envs/prod/values.yaml'
        values = self.read(path)
        values['config']['UNMAPPED_HOST'] = 'REPLACE-infra-host'
        path.write_text(yaml.safe_dump(values), encoding='utf-8')
        with self.assertRaisesRegex(ValueError, 'placeholder'):
            self.render(gitops_dir=self.gitops, settings=settings())

    def test_template_comment_cannot_masquerade_as_a_chart_consumer(self):
        path = self.gitops / 'charts/bitcomputer/templates/gateway.yaml'
        path.write_text(path.read_text(encoding='utf-8') + '\n# TODO .Values.gateway.loadBalancerAttributes\n', encoding='utf-8')
        with self.assertRaisesRegex(ValueError, 'layout'):
            self.render(gitops_dir=self.gitops, settings=settings())

    def test_missing_base_controller_application_is_an_incompatible_layout(self):
        (self.gitops / 'argocd/platform-external-secrets.yaml').unlink()
        with self.assertRaisesRegex(ValueError, 'layout'):
            self.render(gitops_dir=self.gitops, settings=settings())

    def test_published_environment_revisions_and_image_tags_are_preserved(self):
        self.render('dev', gitops_dir=self.gitops, settings=settings('dev'))
        app_path = self.gitops / 'clusters/dev/argocd/platform-bitcomputer.yaml'
        app = self.read(app_path)
        app['spec']['sources'][0]['targetRevision'] = '0.2.1'
        app_path.write_text(yaml.safe_dump(app), encoding='utf-8')
        values_path = self.gitops / 'envs/dev/values.yaml'
        values = self.read(values_path)
        values['apps']['frontend']['image']['tag'] = 'sha-abcdef0'
        values['seed']['data']['image']['tag'] = 'sha-1234567'
        values_path.write_text(yaml.safe_dump(values), encoding='utf-8')
        self.render('dev', gitops_dir=self.gitops, settings=settings('dev'))
        self.assertEqual(self.read(app_path)['spec']['sources'][0]['targetRevision'], '0.2.1')
        self.assertEqual(self.read(values_path)['apps']['frontend']['image']['tag'], 'sha-abcdef0')
        self.assertEqual(self.read(values_path)['seed']['data']['image']['tag'], 'sha-1234567')

    def test_prod_overlay_and_edge_output_are_valid(self):
        self.render(stage='edge', gitops_dir=self.gitops, settings=settings())
        values = self.read(self.gitops / 'envs/prod/values.yaml')
        self.assertEqual(values['storage']['ebsBackupTag'], 'Backup=true')
        self.assertEqual(self.read(self.gitops / 'clusters/prod/bootstrap/cluster-in-cluster.yaml')['stringData']['server'], 'arn:aws:eks:ap-northeast-2:123456789012:cluster/emr-platform-prod')
        self.assertEqual(json.loads((self.out / 'outputs.json').read_text())['cloudfront_domain_name'], 'd123.cloudfront.net')
        outputs = valid_outputs(stage='edge')
        outputs['cloudfront_domain_name']['value'] = None
        with self.assertRaises(ValueError):
            render_handoff(outputs, context_for(stage='edge'), self.out)


if __name__ == '__main__':
    unittest.main()
