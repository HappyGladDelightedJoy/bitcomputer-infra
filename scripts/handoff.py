#!/usr/bin/env python3
"""Render an explicit nonsecret whitelist; never print raw Terraform outputs."""
import argparse
import copy
import json
import os
from pathlib import Path
import re
import sys

import yaml

if __package__:
    from .deploy_contract import STAGES, STAGE_FLAGS, infer_stage, stage_variables
else:
    from deploy_contract import STAGES, STAGE_FLAGS, infer_stage, stage_variables

ROOT = Path(__file__).resolve().parents[1]
CONTEXT_KEYS = {'environment', 'stage', 'account_id', 'region', 'cluster_name', 'project_name', 'source_sha', 'plan_run_id'}
BASE_OUTPUTS = ('vpc_id', 'private_app_subnet_ids', 'rds_address', 'redis_primary_endpoint',
                'mq_amqps_endpoint', 'rds_master_user_secret_arn', 'mq_secret_arn', 'efs_id',
                'efs_failback_access_points',
                'argocd_capability_role_arn', 'argocd_cluster_arn', 'argocd_gitops_repo_url',
                'logs_bucket', 'backup_selection_tag', 'alb_access_log_attributes', 'deployment_contract')
CLUSTER_OUTPUTS = ('karpenter_controller_role_arn', 'karpenter_node_instance_profile_name', 'karpenter_interruption_queue_name')
CONTRACT_KEYS = {'environment', 'region', 'cluster_name', 'project_name', *STAGE_FLAGS, 'alb_arn',
                 'enable_cloudwatch_observability', 'mq_log_group_name'}


def ensure(condition, message):
    if not condition:
        raise ValueError(message)


def present(value):
    if isinstance(value, str):
        return bool(value.strip()) and 'REPLACE' not in value.upper() and '\n' not in value and '\r' not in value
    if isinstance(value, dict):
        return bool(value) and all(present(v) for v in value.values())
    if isinstance(value, list):
        return bool(value) and all(present(v) for v in value)
    return value is not None


def required_output(outputs, name):
    item = outputs.get(name)
    ensure(isinstance(item, dict) and item.get('sensitive') is False and present(item.get('value')),
           f'Missing, sensitive or invalid required output: {name}')
    return copy.deepcopy(item['value'])


def pattern(value, expression, name):
    ensure(isinstance(value, str) and re.fullmatch(expression, value) is not None, f'Invalid {name}')


def role_arn(value, context, name):
    pattern(value, rf'arn:aws:iam::{context["account_id"]}:role/[A-Za-z0-9+=,.@_/-]+', name)


def validate(outputs, context):
    ensure(isinstance(context, dict) and set(context) == CONTEXT_KEYS, 'Invalid handoff context fields')
    ensure(context['environment'] in ('dev', 'prod') and context['stage'] in STAGES, 'Invalid environment/stage')
    pattern(context['account_id'], r'\d{12}', 'account')
    pattern(context['region'], r'[a-z]{2}(?:-[a-z]+)+-\d', 'region')
    for key in ('cluster_name', 'project_name'):
        pattern(context[key], r'[A-Za-z0-9][A-Za-z0-9_-]*', key)
    pattern(context['source_sha'], r'[a-f0-9]{40}', 'source SHA')
    if context['plan_run_id'] is not None:
        pattern(context['plan_run_id'], r'[1-9]\d*', 'plan run ID')
    keys = list(BASE_OUTPUTS)
    if context['stage'] != 'foundation':
        keys.extend(CLUSTER_OUTPUTS)
    if context['stage'] == 'edge':
        keys.append('cloudfront_domain_name')
    # The contract legitimately contains an empty ALB ARN before edge.
    contract_item = outputs.get('deployment_contract', {})
    ensure(contract_item.get('sensitive') is False, 'Sensitive or missing deployment_contract')
    contract = contract_item.get('value')
    ensure(isinstance(contract, dict) and set(contract) == CONTRACT_KEYS, 'Invalid deployment_contract fields')
    ensure(all(contract.get(k) == context[k] for k in ('environment', 'region', 'cluster_name', 'project_name')),
           'Output/context identity mismatch')
    ensure(all(type(contract.get(k)) is bool for k in (*STAGE_FLAGS, 'enable_cloudwatch_observability')),
           'Invalid deployment flags')
    ensure(infer_stage(contract) == context['stage'], 'Output/context phase mismatch')
    ensure(isinstance(contract.get('mq_log_group_name'), str), 'Invalid MQ log group name')
    # The import is not a phase flag - it lands in a later apply - so it is fed back in rather than
    # compared. stage_variables still rejects a name that is not a broker general log group.
    expected = stage_variables(context['stage'], None, contract.get('alb_arn', ''),
                               contract.get('mq_log_group_name', ''))
    ensure(all(contract.get(k) == v for k, v in expected.items()), 'Inconsistent deployment flags')
    result = {k: required_output(outputs, k) for k in keys if k != 'deployment_contract'}
    result['deployment_contract'] = copy.deepcopy(contract)
    account, region = context['account_id'], context['region']
    pattern(result['vpc_id'], r'vpc-[a-f0-9]+', 'VPC ID')
    subnets = result['private_app_subnet_ids']
    ensure(isinstance(subnets, list) and len(subnets) == 3 and len(set(subnets)) == 3, 'Expected three ordered app subnets')
    for subnet in subnets:
        pattern(subnet, r'subnet-[a-f0-9]+', 'subnet ID')
    for key in ('rds_address', 'redis_primary_endpoint', 'mq_amqps_endpoint', 'cloudfront_domain_name'):
        if key in result:
            pattern(result[key], r'[A-Za-z0-9](?:[A-Za-z0-9.-]*[A-Za-z0-9])?\.[A-Za-z]{2,}', key + ' hostname (no scheme/port)')
    for key in ('rds_master_user_secret_arn', 'mq_secret_arn'):
        pattern(result[key], rf'arn:aws:secretsmanager:{region}:{account}:secret:[A-Za-z0-9/_+=.@!-]+', key)
    pattern(result['efs_id'], r'fs-[a-f0-9]+', 'EFS ID')
    access_points = result['efs_failback_access_points']
    ensure(isinstance(access_points, dict) and set(access_points) == {'images', 'certificates'},
           'Invalid EFS failback access point fields')
    for name, access_point_id in access_points.items():
        pattern(access_point_id, r'fsap-[a-f0-9]+', f'{name} EFS access point ID')
    for key in ('argocd_capability_role_arn', 'karpenter_controller_role_arn'):
        if key in result:
            role_arn(result[key], context, key)
    for key in ('karpenter_node_instance_profile_name', 'karpenter_interruption_queue_name'):
        if key in result:
            pattern(result[key], r'[A-Za-z0-9_+=,.@-]+', key)
    ensure(result['argocd_cluster_arn'] == f'arn:aws:eks:{region}:{account}:cluster/{context["cluster_name"]}', 'Cluster ARN mismatch')
    pattern(result['argocd_gitops_repo_url'], rf'https://codeconnections\.{region}\.amazonaws\.com/git-http/{account}/{region}/[A-Za-z0-9-]+/HappyGladDelightedJoy/bitcomputer-gitops\.git', 'GitOps CodeConnections URL')
    pattern(result['logs_bucket'], r'[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]', 'logs bucket')
    tag = result['backup_selection_tag']
    ensure(isinstance(tag, dict) and set(tag) == {'key', 'value'}, 'Invalid backup tag fields')
    for value in tag.values():
        pattern(value, r'[A-Za-z0-9 _.:/@+-]+', 'backup tag')
    attrs = result['alb_access_log_attributes']
    ensure(attrs == {'access_logs.s3.enabled': 'true', 'access_logs.s3.bucket': result['logs_bucket'], 'access_logs.s3.prefix': 'alb'}, 'Invalid ALB log attributes')
    return result


def validate_settings(settings, context):
    ensure(isinstance(settings, dict) and set(settings) <= {'llm_gateway_role_arn', 'llm_gateway_role_binding', 'identity_center'}, 'Unknown handoff settings')
    if 'llm_gateway_role_arn' in settings:
        ensure(present(settings['llm_gateway_role_arn']), 'Invalid llm gateway role setting')
        role_arn(settings['llm_gateway_role_arn'], context, 'llm gateway role')
        expected = {key: context[key] for key in ('environment', 'cluster_name')}
        ensure(settings.get('llm_gateway_role_binding') == expected,
               'Supplied llm gateway role requires matching environment and cluster binding')
    else:
        ensure('llm_gateway_role_binding' not in settings, 'Role binding requires an explicit llm gateway role ARN')
    if 'identity_center' in settings:
        identity = settings['identity_center']
        ensure(isinstance(identity, dict) and set(identity) == {'instance_arn', 'region', 'admin_id', 'admin_type'}, 'Identity Center requires explicit instance/region/admin ID/type')
        ensure(present(identity), 'Identity Center settings contain placeholders')
        pattern(identity['instance_arn'], r'arn:aws:sso:::instance/(?:sso)?ins-[a-zA-Z0-9]+', 'Identity Center instance')
        pattern(identity['region'], r'[a-z]{2}(?:-[a-z]+)+-\d', 'Identity Center region')
        pattern(identity['admin_id'], r'(?:[a-f0-9]{10}-)?[a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12}', 'Identity Center admin ID')
        ensure(identity['admin_type'] in ('SSO_USER', 'SSO_GROUP'), 'Invalid Identity Center admin type')


def update_values(values, outputs, context, settings=None):
    data = validate(outputs, context)
    settings = settings or {}
    validate_settings(settings, context)
    result = copy.deepcopy(values)
    result.setdefault('global', {})['registry'] = f'{context["account_id"]}.dkr.ecr.{context["region"]}.amazonaws.com'
    config = result.setdefault('config', {})
    for target, key in [('MYSQL_HOST', 'rds_address'), ('REDIS_HOST', 'redis_primary_endpoint'),
                        ('RABBITMQ_HOST', 'mq_amqps_endpoint'), ('SPRING_RABBITMQ_HOST', 'mq_amqps_endpoint')]:
        config[target] = data[key]
    for target, key in [('rds', 'rds_master_user_secret_arn'), ('mq', 'mq_secret_arn')]:
        result.setdefault('externalSecrets', {}).setdefault(target, {})['secretArn'] = data[key]
    result['externalSecrets'].setdefault('app', {})['secretName'] = f'{context["project_name"]}/{context["environment"]}/app'
    result.setdefault('storage', {}).setdefault('efs', {})['fileSystemId'] = data['efs_id']
    result['storage']['efs']['accessPoints'] = copy.deepcopy(data['efs_failback_access_points'])
    tag = data['backup_selection_tag']
    result['storage']['ebsBackupTag'] = f'{tag["key"]}={tag["value"]}'
    gateway = result.setdefault('gateway', {})
    gateway['scheme'] = 'internal'
    gateway['loadBalancerAttributes'] = [{'key': k, 'value': v} for k, v in sorted(data['alb_access_log_attributes'].items())]
    if settings.get('llm_gateway_role_arn'):
        result.setdefault('serviceAccounts', {}).setdefault('llmGateway', {})['roleArn'] = settings['llm_gateway_role_arn']
    return result


def yaml_text(data):
    return yaml.safe_dump(data, sort_keys=False, allow_unicode=True)


def cluster_config(data, context):
    cfg = yaml.safe_load((ROOT / 'eksctl/cluster-prod.yaml').read_text(encoding='utf-8'))
    # Structured template has fixed Seoul AZ ordering matching both Terraform roots.
    ensure(context['region'] == 'ap-northeast-2', 'Cluster template only supports the reviewed Seoul AZ mapping')
    cfg['metadata'].update(name=context['cluster_name'], region=context['region'])
    cfg['vpc']['id'] = data['vpc_id']
    cfg['vpc']['subnets']['private'] = {context['region'] + az: {'id': subnet} for az, subnet in zip('abc', data['private_app_subnet_ids'])}
    for sa in cfg['iam']['serviceAccounts']:
        policy = sa.get('attachPolicy', {})
        for statement in policy.get('Statement', []):
            statement['Resource'] = [s.replace('987622176301', context['account_id']).replace('ap-northeast-2', context['region']).replace('emr-platform/prod', f'{context["project_name"]}/{context["environment"]}').replace('emr-platform-prod', context['cluster_name']) for s in statement['Resource']]
    if data['deployment_contract']['enable_cloudwatch_observability']:
        cfg['addons'].append({'name': 'amazon-cloudwatch-observability'})
        cfg['managedNodeGroups'][0]['iam'] = {'withAddonPolicies': {'cloudWatch': True}}
    return cfg


def capability_config(data, context, identity):
    """Fill the reviewed capability template; never build the structure here.

    Reading the same file the repository documents keeps one shape in one place.
    Building it inline let the template drift into a file nobody ran.
    """
    cfg = yaml.safe_load((ROOT / 'eksctl/argocd-capability.yaml').read_text(encoding='utf-8'))
    ensure(isinstance(cfg.get('capabilities'), list) and len(cfg['capabilities']) == 1,
           'Capability template must declare exactly one capability')
    cfg['metadata'].update(name=context['cluster_name'], region=context['region'])
    capability = cfg['capabilities'][0]
    ensure(capability.get('type') == 'ARGOCD', 'Capability template must stay an Argo CD capability')
    # RETAIN keeps Application CRs when the capability goes; never silently flip it.
    ensure(capability.get('deletePropagationPolicy') == 'RETAIN',
           'Capability template must keep deletePropagationPolicy RETAIN')
    capability['roleArn'] = data['argocd_capability_role_arn']
    argocd = capability['configuration']['argocd']
    argocd['awsIdc'] = {'idcInstanceArn': identity['instance_arn'], 'idcRegion': identity['region']}
    argocd['rbacRoleMappings'] = [{'role': 'ADMIN',
                                   'identities': [{'id': identity['admin_id'], 'type': identity['admin_type']}]}]
    return cfg


BOOTSTRAP_FILES = ('bootstrap-cluster.yaml', 'bootstrap-appproject.yaml', 'bootstrap-root-app.yaml')


def bootstrap_manifests(data, context):
    """The three objects that must exist before the root Application can sync.

    Managed Argo CD does not register the cluster it runs beside, and every
    Application uses project default, so the cluster Secret and the AppProject
    have to precede root. Both carry values only Terraform knows - the cluster
    ARN and the CodeConnections URL - which is why they are rendered here from
    outputs instead of being hand-filled in the GitOps repository.

    The Secret holds no credential: managed Argo CD reaches the cluster by ARN.

    bitcomputer-gitops keeps reviewed copies under bootstrap/. Once root syncs,
    argocd/root-app.yaml in git is authoritative and self-heals any difference.
    """
    cluster = data['argocd_cluster_arn']
    return {
        'bootstrap-cluster.yaml': {
            'apiVersion': 'v1', 'kind': 'Secret',
            'metadata': {'name': 'in-cluster', 'namespace': 'argocd',
                         'labels': {'argocd.argoproj.io/secret-type': 'cluster'}},
            'type': 'Opaque',
            'stringData': {'name': 'in-cluster', 'server': cluster, 'project': 'default'},
        },
        'bootstrap-appproject.yaml': {
            'apiVersion': 'argoproj.io/v1alpha1', 'kind': 'AppProject',
            'metadata': {'name': 'default', 'namespace': 'argocd'},
            'spec': {
                'description': f'BitComputer EMR {context["environment"]}',
                'sourceNamespaces': ['argocd'],
                'sourceRepos': ['*'],
                'destinations': [{'server': cluster, 'namespace': '*'},
                                 {'name': 'in-cluster', 'namespace': '*'}],
                'clusterResourceWhitelist': [{'group': '*', 'kind': '*'}],
            },
        },
        'bootstrap-root-app.yaml': {
            'apiVersion': 'argoproj.io/v1alpha1', 'kind': 'Application',
            'metadata': {'name': 'root', 'namespace': 'argocd',
                         'finalizers': ['resources-finalizer.argocd.argoproj.io']},
            'spec': {
                'project': 'default',
                'source': {'repoURL': data['argocd_gitops_repo_url'], 'targetRevision': 'release', 'path': 'argocd'},
                'destination': {'name': 'in-cluster', 'namespace': 'argocd'},
                'syncPolicy': {'automated': {'selfHeal': True, 'prune': True},
                               'syncOptions': ['CreateNamespace=true']},
            },
        },
    }


def render_handoff(outputs, context, out, settings=None, gitops_dir=None):
    data = validate(outputs, context)
    settings = settings or {}
    validate_settings(settings, context)
    actions = {
        'manual_bootstrap': 'Mirror pinned external images/charts to ECR; create EKS with eksctl, authorize CodeConnections, create capability, apply delivery, then apply the three generated bootstrap files from VPC-connected Bastion.',
        'app_secrets': 'Create application Secrets Manager values manually; this handoff contains ARNs/names only.',
        'gitops_app': 'For cross-repository PRs configure GITOPS_APP_ID and GITOPS_APP_PRIVATE_KEY for an installation scoped to bitcomputer-gitops with Contents and Pull requests write.',
    }
    if 'identity_center' not in settings:
        actions['identity_center'] = 'Supply identity_center instance_arn, region, admin_id and admin_type explicitly; no capability config was generated.'
    if context['stage'] == 'foundation':
        actions['cluster_phase'] = 'Create the cluster using the generated eksctl config, then apply the cluster phase before generating the GitOps overlay.'
    if 'llm_gateway_role_arn' not in settings:
        actions['llm_gateway_role'] = f'Read Outputs[OutputKey=Role1].OutputValue from CloudFormation stack eksctl-{context["cluster_name"]}-addon-iamserviceaccount-bitcomputer-llm-gateway and supply llm_gateway_role_arn plus llm_gateway_role_binding with environment={context["environment"]} and cluster_name={context["cluster_name"]}; verify account and cluster OIDC trust.'
    eligible = context['stage'] != 'foundation' and 'llm_gateway_role_arn' in settings
    if gitops_dir is None:
        actions['gitops_checkout'] = 'Supply an explicit disposable checkout of bitcomputer-gitops main; promote the reviewed chart layout first if absent.'
    values = update_values({}, outputs, context, settings)
    files = {
        'outputs.json': json.dumps(data, indent=2, sort_keys=True) + '\n',
        'provenance.json': json.dumps({'mode': 'current-state-export' if context['plan_run_id'] is None else 'saved-plan-apply', 'context': context,
                                     'note': 'source_sha identifies the generator commit; export does not prove this commit applied the state.' if context['plan_run_id'] is None else 'source_sha and plan_run_id identify the applied saved plan.'}, indent=2) + '\n',
        f'cluster-{context["environment"]}.yaml': yaml_text(cluster_config(data, context)),
        'values-infra.yaml': yaml_text(values),
    }
    files.update({name: yaml_text(document) for name, document in bootstrap_manifests(data, context).items()})
    if 'identity_center' in settings:
        files['argocd-capability.yaml'] = yaml_text(capability_config(data, context, settings['identity_center']))
    if gitops_dir is not None and eligible:
        if __package__:
            from .handoff_gitops import prepare_overlay
        else:
            from handoff_gitops import prepare_overlay
        actions.update(prepare_overlay(Path(gitops_dir), data, context, settings, outputs))
    requirements = {'gitops_patch_prepared': bool(eligible and gitops_dir is not None), 'required_actions': actions}
    files['requirements.json'] = json.dumps(requirements, indent=2, sort_keys=True) + '\n'
    out = Path(out)
    allowed = {'outputs.json', 'provenance.json', 'cluster-dev.yaml', 'cluster-prod.yaml', 'values-infra.yaml', 'argocd-capability.yaml', 'requirements.json', *BOOTSTRAP_FILES}
    if out.exists():
        ensure(all(p.is_file() and not p.is_symlink() and p.name in allowed for p in out.iterdir()), 'Handoff output directory contains unexpected files')
    out.mkdir(parents=True, exist_ok=True)
    for path in out.iterdir():
        if path.name not in files:
            path.unlink()
    for name, text in files.items():
        (out / name).write_text(text, encoding='utf-8')
    return requirements


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--outputs', required=True, type=Path)
    parser.add_argument('--context', required=True, type=Path)
    parser.add_argument('--out', required=True, type=Path)
    parser.add_argument('--settings', type=Path)
    parser.add_argument('--gitops-dir', type=Path)
    args = parser.parse_args(argv)
    read = lambda path: json.loads(path.read_text(encoding='utf-8'))
    result = render_handoff(read(args.outputs), read(args.context), args.out,
                            settings=read(args.settings) if args.settings else {}, gitops_dir=args.gitops_dir)
    summary = 'Nonsecret handoff generated. Review requirements.json before bootstrap or GitOps promotion.\n'
    summary += '\n'.join(f'- {key}: {value}' for key, value in result['required_actions'].items()) + '\n'
    print(summary)
    if os.environ.get('GITHUB_STEP_SUMMARY'):
        with open(os.environ['GITHUB_STEP_SUMMARY'], 'a', encoding='utf-8') as stream:
            stream.write(summary)


if __name__ == '__main__':
    try:
        main()
    except (ValueError, KeyError, TypeError, OSError, yaml.YAMLError):
        print('Handoff failed closed: verify required nonsecret outputs, settings and expected GitOps layout; raw data withheld.', file=sys.stderr)
        sys.exit(1)
