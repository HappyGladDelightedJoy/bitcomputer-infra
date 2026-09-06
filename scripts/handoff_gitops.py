#!/usr/bin/env python3
"""Patch an explicitly supplied GitOps checkout; optional read-only AWS/PR guards."""
import argparse
import json
from pathlib import Path
import re
import subprocess
import sys

import yaml

if __package__:
    from .handoff import ensure, role_arn, update_values, validate_settings, yaml_text
else:
    from handoff import ensure, role_arn, update_values, validate_settings, yaml_text


def read_yaml(path):
    return yaml.safe_load(path.read_text(encoding='utf-8'))


def prepare_overlay(root, data, context, settings, outputs):
    """Validate and prepare every change in memory before writing any source file."""
    root = root.resolve()
    environment = context['environment']
    prefix = f'clusters/{environment}'
    required = ['charts/bitcomputer/Chart.yaml', 'charts/bitcomputer/values.yaml',
                'charts/bitcomputer/templates/gateway.yaml', 'charts/bitcomputer/templates/storage.yaml',
                'envs/prod/values.yaml', 'bootstrap/root-app.yaml', 'bootstrap/cluster-in-cluster.yaml',
                'bootstrap/appproject-default.yaml', 'argocd/root-app.yaml', 'argocd/platform-bitcomputer.yaml',
                'argocd/platform-karpenter.yaml', 'argocd/platform-aws-load-balancer-controller.yaml',
                'argocd/platform-external-secrets.yaml', 'argocd/platform-karpenter-resources.yaml',
                'argocd/platform-metrics-server.yaml',
                'argocd/platform-external-secrets-store.yaml', 'argocd/platform-gateway-api-crds.yaml',
                'platform/karpenter/resources/ec2nodeclass.yaml', 'platform/karpenter/resources/nodepool-general.yaml',
                'platform/karpenter/resources/nodepool-ai.yaml', 'platform/external-secrets/clustersecretstore.yaml']
    ensure(all((root / p).is_file() and not (root / p).is_symlink() for p in required),
           'Incompatible GitOps layout: promote the reviewed charts/bitcomputer layout to main first')
    changes = {}
    gateway_path = 'charts/bitcomputer/templates/gateway.yaml'
    gateway = (root / gateway_path).read_text(encoding='utf-8')
    marker = '  scheme: {{ .Values.gateway.scheme }}'
    knob = '  {{- with .Values.gateway.loadBalancerAttributes }}\n  loadBalancerAttributes:\n    {{- toYaml . | nindent 4 }}\n  {{- end }}'
    ensure(marker in gateway, 'Incompatible gateway template layout')
    if '.Values.gateway.loadBalancerAttributes' not in gateway:
        gateway = gateway.replace(marker, marker + '\n' + knob, 1)
    else:
        ensure(knob in gateway, 'Incompatible gateway attributes consumer layout')
    changes[gateway_path] = gateway
    storage_path = 'charts/bitcomputer/templates/storage.yaml'
    storage = (root / storage_path).read_text(encoding='utf-8')
    old = 'tagSpecification_1: "Backup=true"'
    new = 'tagSpecification_1: {{ .Values.storage.ebsBackupTag | default "Backup=true" | quote }}'
    ensure(old in storage or new in storage, 'Incompatible storage template layout')
    changes[storage_path] = storage.replace(old, new, 1)
    registry = f'{context["account_id"]}.dkr.ecr.{context["region"]}.amazonaws.com'

    def sources(document):
        spec = document.get('spec', {})
        return spec.get('sources', [spec['source']] if 'source' in spec else [])

    def rewrite(node):
        if isinstance(node, list):
            return [rewrite(n) for n in node]
        if not isinstance(node, dict):
            return node
        result = {k: rewrite(v) for k, v in node.items()}
        for key in ('repoURL', 'repository'):
            value = result.get(key)
            if isinstance(value, str):
                if value.startswith('https://codeconnections.'):
                    result[key] = data['argocd_gitops_repo_url']
                elif re.match(r'\d{12}\.dkr\.ecr\.[a-z0-9-]+\.amazonaws\.com/', value):
                    result[key] = registry + '/' + value.split('/', 1)[1]
        return result

    paths = []
    for directory in ('bootstrap', 'argocd', 'platform/karpenter/resources', 'platform/external-secrets'):
        # Preserve environment-specific image/chart versions and custom settings on re-generation.
        source = root / prefix / directory
        if not source.is_dir():
            source = root / directory
        expected_names = {p.name for p in (root / directory).glob('*.yaml')}
        ensure(expected_names <= {p.name for p in source.glob('*.yaml')},
               'Incomplete existing environment GitOps layout; restore the missing platform definitions')
        paths.extend((p, f'{prefix}/{directory}/{p.name}') for p in sorted(source.glob('*.yaml')))
    try:
        for path, target in paths:
            document = rewrite(read_yaml(path))
            ensure(isinstance(document, dict), 'Incompatible YAML layout')
            kind, name = document.get('kind'), document.get('metadata', {}).get('name')
            if kind == 'Application':
                for source in sources(document):
                    if source.get('path') == 'argocd':
                        source['path'] = prefix + '/argocd'
                    elif source.get('path') in ('platform/karpenter/resources', 'platform/external-secrets'):
                        source['path'] = prefix + '/' + source['path']
                    if source.get('chart') == 'bitcomputer':
                        source['helm']['valueFiles'] = [f'$values/envs/{environment}/values.yaml']
                    elif source.get('chart') == 'karpenter':
                        values = source['helm']['valuesObject']
                        values['settings'].update(clusterName=context['cluster_name'], interruptionQueue=data['karpenter_interruption_queue_name'])
                        values['serviceAccount']['annotations']['eks.amazonaws.com/role-arn'] = data['karpenter_controller_role_arn']
                    elif source.get('chart') == 'aws-load-balancer-controller':
                        source['helm']['valuesObject'].update(clusterName=context['cluster_name'], region=context['region'], vpcId=data['vpc_id'])
                if name == 'root':
                    document['spec']['source']['path'] = prefix + '/argocd'
            elif kind == 'Secret' and name == 'in-cluster':
                document['stringData']['server'] = data['argocd_cluster_arn']
            elif kind == 'AppProject':
                document['spec']['description'] = f'BitComputer EMR {environment}'
                for destination in document['spec']['destinations']:
                    if 'server' in destination:
                        destination['server'] = data['argocd_cluster_arn']
            elif kind == 'EC2NodeClass':
                spec = document['spec']
                spec['instanceProfile'] = data['karpenter_node_instance_profile_name']
                spec['subnetSelectorTerms'] = [{'tags': {'karpenter.sh/discovery': context['cluster_name']}}]
                spec['securityGroupSelectorTerms'] = [{'tags': {'karpenter.sh/discovery': context['cluster_name']}}]
            elif kind == 'ClusterSecretStore':
                document['spec']['provider']['aws']['region'] = context['region']
            text = yaml_text(document)
            ensure('REPLACE' not in text, 'Unfilled infra placeholder in GitOps layout')
            changes[target] = text
        values_path = f'envs/{environment}/values.yaml'
        original_values = read_yaml(root / values_path if (root / values_path).is_file() else root / 'envs/prod/values.yaml')
        values = update_values(original_values, outputs, context, settings)
        def check_placeholders(node, path=()):
            if isinstance(node, dict):
                for key, value in node.items():
                    check_placeholders(value, (*path, key))
            elif isinstance(node, list):
                for index, value in enumerate(node):
                    check_placeholders(value, (*path, index))
            elif isinstance(node, str) and 'REPLACE' in node.upper():
                image_tag = (len(path) == 4 and path[0] == 'apps' and path[2:] == ('image', 'tag')) or path == ('seed', 'data', 'image', 'tag')
                ensure(image_tag, 'Unfilled infra placeholder in GitOps values')
        check_placeholders(values)
        changes[values_path] = yaml_text(values)
    except (KeyError, TypeError, yaml.YAMLError) as exc:
        raise ValueError('Incompatible GitOps layout: required chart fields are missing') from exc
    for relative in changes:
        target = root / relative
        ensure(target.resolve().is_relative_to(root) and not target.is_symlink(), 'GitOps layout contains unsafe paths')
    for relative, text in changes.items():
        target = root / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding='utf-8')
    chart = read_yaml(root / 'charts/bitcomputer/Chart.yaml')
    return {
        'chart_publication': f'Template inputs for ALB logs and EBS backup tags were patched. If chart {chart["version"]} has never been published, publish it first. If already published, release a new chart version/tag and explicitly update this environment Application targetRevision after publication. This patch preserves every chart version; current remote OCI rendering does not gain new knobs until the patched chart is published and selected.',
        'app_images': 'Existing apps.*.image.tag and seed.data.image.tag are preserved. App repository owners must publish/promote any REPLACE-sha7/unpinned tags before deployment.',
        'security_group_discovery': f'Before Karpenter sync, verify the actual cluster security group has karpenter.sh/discovery={context["cluster_name"]}; add the tag manually if absent. No tag existence was inferred.',
        'existing_storage_class': 'Existing StorageClass parameters are immutable: a changed backup tag needs an explicitly reviewed migration/recreation plan. This does not retag existing EBS volumes. Current defaults preserve prod Backup=true and use Backup=dev for a new dev cluster.',
    }


def run(argv):
    return subprocess.run(argv, capture_output=True, text=True, encoding='utf-8', check=True).stdout


def check_pr_order(repository, environment, run_id, attempt, command=run):
    ensure(repository == 'HappyGladDelightedJoy/bitcomputer-gitops', 'Unexpected GitOps repository')
    ensure(environment in ('dev', 'prod') and re.fullmatch(r'[1-9]\d*', run_id) and re.fullmatch(r'[1-9]\d*', attempt), 'Invalid handoff PR selector')
    # Fetch all pages, not just the first 30/100 PRs: old runs must not evade ordering.
    raw = command(['gh', 'api', '--paginate', '--slurp', f'repos/{repository}/pulls?state=all&per_page=100'])
    pages = json.loads(raw)
    rows = [row for page in pages for row in page] if pages and isinstance(pages[0], list) else pages
    prefix = f'infra-handoff/{environment}/'
    for row in rows:
        head = row.get('headRefName') or row.get('head', {}).get('ref', '')
        if not head.startswith(prefix):
            continue
        match = re.fullmatch(re.escape(prefix) + r'([1-9]\d*)-([1-9]\d*)', head)
        ensure(match is not None, 'Resolve an unrecognized pending handoff branch before export')
        newer = (int(match[1]), int(match[2])) >= (int(run_id), int(attempt))
        ensure(row.get('state', '').lower() != 'open' and not newer,
               'Resolve the existing same-environment handoff PR or newer run first, then dispatch export; Terraform is already applied and must not be reapplied')
    return f'{prefix}{run_id}-{attempt}'


def resolve_role(context, settings, command=run):
    """Optional API-only lookup. Missing stack/permission leaves an explicit requirement."""
    validate_settings(settings, context)
    if settings.get('llm_gateway_role_arn') or context['stage'] == 'foundation':
        return settings
    stack = f'eksctl-{context["cluster_name"]}-addon-iamserviceaccount-bitcomputer-llm-gateway'
    try:
        response = json.loads(command(['aws', 'cloudformation', 'describe-stacks', '--stack-name', stack, '--region', context['region'], '--output', 'json']))
        candidates = [o['OutputValue'] for s in response.get('Stacks', []) for o in s.get('Outputs', []) if o.get('OutputKey') == 'Role1']
        ensure(len(candidates) == 1, 'Missing Role1 output')
        role_arn(candidates[0], context, 'eksctl llm gateway role')
    except (subprocess.CalledProcessError, OSError, ValueError, KeyError, TypeError):
        print('eksctl role lookup unavailable or mismatched; requirements.json will list the explicit manual role setting.')
        return settings
    return {**settings, 'llm_gateway_role_arn': candidates[0],
            'llm_gateway_role_binding': {key: context[key] for key in ('environment', 'cluster_name')}}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='action', required=True)
    resolver = sub.add_parser('resolve-role')
    resolver.add_argument('--context', type=Path, required=True)
    resolver.add_argument('--settings', type=Path)
    resolver.add_argument('--out', type=Path, required=True)
    order = sub.add_parser('check-pr-order')
    order.add_argument('--environment', required=True)
    order.add_argument('--run-id', required=True)
    order.add_argument('--attempt', required=True)
    args = parser.parse_args(argv)
    if args.action == 'resolve-role':
        context = json.loads(args.context.read_text(encoding='utf-8'))
        settings = json.loads(args.settings.read_text(encoding='utf-8')) if args.settings and args.settings.is_file() else {}
        result = resolve_role(context, settings)
        args.out.write_text(json.dumps(result, indent=2) + '\n', encoding='utf-8')
    else:
        print(check_pr_order('HappyGladDelightedJoy/bitcomputer-gitops', args.environment, args.run_id, args.attempt))


if __name__ == '__main__':
    try:
        main()
    except (ValueError, KeyError, TypeError, OSError, subprocess.CalledProcessError):
        print('GitOps handoff failed: verify chart layout, scoped App credentials, and resolve any pending/newer environment handoff PR before dispatching export. No Terraform rollback occurred.', file=sys.stderr)
        sys.exit(1)
