#!/usr/bin/env python3
"""Render non-secret GCP GitOps configuration; never promote a DB or change DNS."""
import argparse
import json
from pathlib import Path
import re
import sys

from common import ConfigError, CommandError, read_json, require, run_json, sanitize_handoff, service_account, write_config
from platform_addons import eso_values
from service import build_values, check_writable_primary


def check_gke_version(version):
    match = re.fullmatch(r'(\d+)\.(\d+)\.(\d+)-gke\.(\d+)', version or '')
    require(match is not None and tuple(map(int, match.groups())) >= (1, 35, 2, 1751000),
            'Gateway Cloud CDN은 실제 GKE 버전 1.35.2-gke.1751000 이상이 필요합니다')


def git_info(outputs):
    infra = sanitize_handoff(outputs['handoff']['value'])
    info = outputs['gitops_handoff']['value']
    require(isinstance(info, dict), 'gitops_enabled apply가 필요합니다')
    require(info['project_id'] == infra['project_id'] and info['region'] == infra['region'], 'GitOps 프로젝트/리전 불일치')
    require(info['repository_enabled'] and info['workload_identity_enabled'], '저장소 연결·Workload Identity apply가 필요합니다')
    for key in ('connection', 'repository'):
        require(re.fullmatch(r'[a-z][a-z0-9-]{2,62}', info[key]) is not None, f'{key} 형식 오류')
    require(re.fullmatch(r'[1-9][0-9]*', str(info.get('project_number', ''))) is not None,
            'GitOps output에 project number가 필요합니다. 현재 stage를 다시 plan/apply하세요')
    expected = f"https://{info['region']}-git.developerconnect.dev/{info['project_number']}/{info['connection']}/{info['repository']}"
    require(info['proxy_url'] == expected, 'Git proxy URL이 Terraform 프로젝트·연결과 다릅니다')
    require(re.fullmatch(r'argocd/[a-z][a-z0-9-]*', info['ksa']) is not None, 'Git reader KSA는 argocd namespace여야 합니다')
    service_account(info['service_account'], infra['project_id'], 'gitops_service_account')
    return infra, info


def obj(kind, name, spec=None, namespace='argocd', api='argoproj.io/v1alpha1'):
    result = {'apiVersion': api, 'kind': kind, 'metadata': {'name': name}}
    if namespace:
        result['metadata']['namespace'] = namespace
    if spec is not None:
        result['spec'] = spec
    return result


def list_doc(items):
    return {'apiVersion': 'v1', 'kind': 'List', 'items': items}


def image_definition(image, registry, component, version):
    require(re.fullmatch(re.escape(registry + '/' + component) + r'@sha256:[0-9a-f]{64}', image) is not None,
            f'{component}: 프로젝트 미러 digest가 필요합니다')
    repository, digest = image.split('@')
    return {'repository': repository, 'tag': f'{version}@{digest}'}


def argocd_values(infra, release):
    cfg = release['argocd']
    require(cfg['chartVersion'] == '10.9.2' and cfg['version'] == 'v3.5.3', '렌더 검증한 Argo CD chart/app 버전이 아닙니다')
    mirror = infra['artifact_registry']['mirror']
    return {
        'fullnameOverride': 'argocd',
        'global': {'image': image_definition(cfg['image'], mirror, 'argocd', cfg['version'])},
        'redis': {'image': image_definition(cfg['redisImage'], mirror, 'argocd-redis', '8.6.4-alpine')},
        'redis-ha': {'enabled': False}, 'dex': {'enabled': False},
        'notifications': {'enabled': False}, 'applicationSet': {'enabled': False},
        'server': {'service': {'type': 'ClusterIP'}, 'ingress': {'enabled': False}},
        'configs': {'cm': {'application.resourceTrackingMethod': 'annotation', 'timeout.reconciliation': '180s'},
                    'params': {'server.insecure': False}},
    }


def repository_access(infra, info):
    ksa = info['ksa'].split('/')[1]
    account = obj('ServiceAccount', ksa, api='v1')
    account['metadata']['annotations'] = {'iam.gke.io/gcp-service-account': info['service_account']}
    generator = obj('GCRAccessToken', 'gitops-token', {
        'projectID': infra['project_id'], 'auth': {'workloadIdentity': {
            'serviceAccountRef': {'name': ksa}, 'clusterProjectID': infra['project_id'],
            'clusterLocation': infra['region'], 'clusterName': infra['cluster_name'],
        }},
    }, api='generators.external-secrets.io/v1alpha1')
    resources = [account, generator]
    for name, kind, url in [('gitops-source', 'git', info['proxy_url']),
                            ('gitops-charts', 'helm', infra['artifact_registry']['charts'])]:
        data = {'type': kind, 'url': url, 'username': 'unused' if kind == 'git' else '{{ .username }}',
                'password': '{{ .password }}'}
        if kind == 'helm':
            data['enableOCI'] = 'true'
        resources.append(obj('ExternalSecret', name, {
            'refreshInterval': '30m', 'refreshPolicy': 'Periodic',
            'target': {'name': name, 'creationPolicy': 'Owner', 'deletionPolicy': 'Retain', 'template': {
                'engineVersion': 'v2', 'metadata': {
                    'labels': {'argocd.argoproj.io/secret-type': 'repository'},
                    'annotations': {'emr.io/token-expiry': '{{ .expiry }}'},
                }, 'data': data,
            }},
            'dataFrom': [{'sourceRef': {'generatorRef': {'apiVersion': generator['apiVersion'],
                         'kind': generator['kind'], 'name': 'gitops-token'}}}],
        }, api='external-secrets.io/v1'))
    return list_doc(resources)


def application(name, chart, version, namespace, values_path, release_name, info, registry, revision, project):
    spec = {'project': project, 'sources': [
        {'repoURL': registry, 'chart': chart, 'targetRevision': version,
         'helm': {'releaseName': release_name, 'valueFiles': ['$values/' + values_path]}},
        {'repoURL': info['proxy_url'], 'targetRevision': revision, 'ref': 'values'},
    ], 'destination': {'server': 'https://kubernetes.default.svc', 'namespace': namespace},
        'syncPolicy': {'automated': {'prune': True, 'selfHeal': True},
                       'syncOptions': ['CreateNamespace=true', 'RespectIgnoreDifferences=true'],
                       'retry': {'limit': 10, 'backoff': {'duration': '30s', 'factor': 2, 'maxDuration': '5m'}}}}
    if chart == 'emr-gcp-dr':
        spec['ignoreDifferences'] = [{'group': 'apps', 'kind': 'Deployment', 'jsonPointers': ['/spec/replicas']}]
    if chart == 'external-secrets':
        spec['syncPolicy']['syncOptions'].append('ServerSideApply=true')
    return obj('Application', name, spec)


def build_bundle(outputs, release, revision='main'):
    infra, info = git_info(outputs)
    require(re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._/-]*', revision) is not None and '..' not in revision, 'Git revision 형식 오류')
    values = build_values(outputs, release, activate=False)
    values['filestore']['gkeVersion'] = release['gke_version']
    values['gateway']['cdn'] = {
        'enabled': True,
        'cacheMode': 'CACHE_ALL_STATIC',
        'defaultTTL': '24h',
        'serveWhileStale': '24h',
    }
    check_gke_version(release['gke_version'])
    registry = infra['artifact_registry']['charts']
    projects = []
    for project, namespace, kinds in [
        ('gcp-bootstrap', 'argocd', []),
        ('gcp-app', values['namespace'], [('', 'PersistentVolume'), ('', 'Namespace')]),
        ('gcp-platform', values['eso']['namespace'],
         [('apiextensions.k8s.io','CustomResourceDefinition'), ('rbac.authorization.k8s.io','ClusterRole'),
          ('rbac.authorization.k8s.io','ClusterRoleBinding'), ('admissionregistration.k8s.io','ValidatingWebhookConfiguration'),
          ('admissionregistration.k8s.io','MutatingWebhookConfiguration'), ('', 'Namespace')]),
    ]:
        projects.append(obj('AppProject', project, {
            'sourceRepos': [info['proxy_url'], registry],
            'destinations': [{'server': 'https://kubernetes.default.svc', 'namespace': namespace}],
            'clusterResourceWhitelist': [{'group': g, 'kind': k} for g, k in kinds],
            'namespaceResourceWhitelist': [{'group': '*', 'kind': '*'}] if project != 'gcp-bootstrap' else [
                {'group': 'argoproj.io', 'kind': 'Application'}],
        }))
    root = obj('Application', 'gcp-dr-root', {
        'project': 'gcp-bootstrap', 'source': {'repoURL': info['proxy_url'], 'targetRevision': revision, 'path': 'gcp/argocd'},
        'destination': {'server': 'https://kubernetes.default.svc', 'namespace': 'argocd'},
        'syncPolicy': {'automated': {'prune': False, 'selfHeal': True}},
    })
    return {
        'envs/gcp-dr/values.yaml': values,
        'platform/gcp/argocd/values.yaml': argocd_values(infra, release),
        'platform/gcp/external-secrets/values.yaml': eso_values(outputs, release),
        'gcp/bootstrap/projects.yaml': list_doc(projects),
        'gcp/bootstrap/repository-access.yaml': repository_access(infra, info),
        'gcp/bootstrap/root-app.yaml': root,
        'gcp/argocd/platform-bitcomputer.yaml': application('gcp-dr-bitcomputer', 'emr-gcp-dr', release['version'],
            values['namespace'], 'envs/gcp-dr/values.yaml', 'emr-dr', info, registry, revision, 'gcp-app'),
        'gcp/argocd/platform-external-secrets.yaml': application('gcp-dr-external-secrets', 'external-secrets',
            release['externalSecrets']['version'], values['eso']['namespace'], 'platform/gcp/external-secrets/values.yaml',
            'external-secrets', info, registry, revision, 'gcp-platform'),
    }


def check_fresh_credentials(records, now):
    require(len(records) == 2, 'Git·OCI 인증 Secret 둘 다 필요합니다')
    for record in records:
        expiry = record.get('metadata', {}).get('annotations', {}).get('emr.io/token-expiry', '')
        require(str(expiry).isdigit() and int(expiry) > now + 300, 'ESO 토큰이 없거나 5분 안에 만료됩니다. 재발급 후 재개하세요')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('operation', choices=['render', 'activation-values'])
    parser.add_argument('--terraform-output', required=True)
    parser.add_argument('--release', required=True)
    parser.add_argument('--output-dir', required=True)
    parser.add_argument('--revision', default='main')
    parser.add_argument('--confirm-project')
    parser.add_argument('--confirm-write-authority', action='store_true')
    args = parser.parse_args()
    try:
        outputs, release = read_json(args.terraform_output), read_json(args.release)
        bundle = build_bundle(outputs, release, args.revision)
        destination = Path(args.output_dir)
        require(not destination.exists(), '새 출력 디렉터리를 지정하세요. 기존 active values는 덮어쓰지 않습니다')
        if args.operation == 'activation-values':
            infra, _ = git_info(outputs)
            require(args.confirm_project == infra['project_id'] and args.confirm_write_authority,
                    'AWS 쓰기 차단·RPO 확인 후 프로젝트와 write authority를 확인해야 합니다')
            live = run_json(['gcloud', 'sql', 'instances', 'describe', infra['sql']['instance_name'],
                             f"--project={infra['project_id']}", '--format=json'])
            check_writable_primary(live)
            values = build_values(outputs, release, activate=True)
            values['filestore']['gkeVersion'] = release['gke_version']
            bundle = {'envs/gcp-dr/values.yaml': values}
        for path, value in bundle.items():
            write_config(destination / path, value)
        print(f'{len(bundle)}개 비민감 YAML 생성. 검토 후 GitOps 브랜치에 반영하세요. push·승격·DNS 변경은 수행하지 않았습니다.')
        return 0
    except (ConfigError, CommandError, KeyError, TypeError, ValueError, OSError) as exc:
        print(f'중단: {exc}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
