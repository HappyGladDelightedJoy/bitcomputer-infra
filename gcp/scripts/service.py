#!/usr/bin/env python3
"""Render non-secret DR values and explicitly deploy a pre-published chart."""
import argparse
import json
from pathlib import Path
import re
import sys

from common import (CommandError, ConfigError, kube_context, name, read_json, read_config,
                    require, run_json, sanitize_handoff, service_account,
                    validate_config, write_json, select)


def export_inputs(outputs):
    fields = ('domain', 'address_name', 'certificate_map', 'security_policy',
              'app_service_account', 'app_ksa', 'eso_ksa', 'filestore_instance',
              'filestore_capacity_gb', 'redis_tls_enabled', 'workload_identity_enabled')
    edge = select(outputs['service_handoff']['value'], fields, 'service_handoff')
    for key in ('filestore_location', 'filestore_zone'):
        if key in outputs['service_handoff']['value']:
            edge[key] = outputs['service_handoff']['value'][key]
    return {'handoff': {'value': sanitize_handoff(outputs['handoff']['value'])},
            'service_handoff': {'value': edge}}


def build_values(outputs, release, *, activate=True):
    infra = sanitize_handoff(outputs['handoff']['value'])
    edge = outputs['service_handoff']['value']
    require(all(infra[key] for key in ('sql', 'redis', 'filestore')), 'SQL·Redis·Filestore를 먼저 생성하세요')
    require(not activate or infra['sql']['role'] == 'primary', '복제본에는 쓰기 앱을 배포할 수 없습니다. 수동 승격 후 output을 갱신하세요')
    require(edge['workload_identity_enabled'] is True, 'GKE 생성 후 Workload Identity 연결 apply가 필요합니다')
    require(edge['redis_tls_enabled'] is True, 'DR Redis는 TLS를 사용해야 합니다')
    require(release.get('redis_tls_compatible') is True, 'Redis AUTH/TLS 호환성을 검증한 앱 이미지가 필요합니다')
    require(re.fullmatch(r'[0-9a-f]{40}', release.get('app_revision', '')) is not None, '검증한 앱 commit SHA가 필요합니다')
    require(re.fullmatch(r'[0-9]+\.[0-9]+\.[0-9]+(?:-[a-z0-9.-]+)?', release['version']) is not None, '차트 버전이 잘못됐습니다')
    require(isinstance(edge['domain'], str) and re.fullmatch(r'[a-z0-9](?:[a-z0-9.-]*[a-z0-9])?\.[a-z]{2,}', edge['domain']), 'HTTPS domain을 설정하세요')
    for key in ('address_name', 'certificate_map', 'security_policy'):
        name(edge[key], key)
    images = {}
    for key in ('frontend', 'springBoot', 'sqlProxy'):
        registry = infra['artifact_registry']['mirror' if key == 'sqlProxy' else 'images']
        value = release['images'][key]
        require(re.fullmatch(re.escape(registry) + r'/[a-z0-9/_-]+@sha256:[0-9a-f]{64}', value) is not None, f'{key}: 해당 프로젝트 Artifact Registry digest가 필요합니다')
        images[key] = value
    app_parts = edge['app_ksa'].split('/')
    eso_parts = edge['eso_ksa'].split('/')
    require(len(app_parts) == len(eso_parts) == 2, 'KSA 형식 오류')
    for item in app_parts + eso_parts:
        name(item, 'KSA')
    service_account(edge['app_service_account'], infra['project_id'], 'app_service_account')
    name(edge['filestore_instance'], 'filestore_instance')
    location = edge.get('filestore_location', edge.get('filestore_zone'))
    require(isinstance(location, str) and re.fullmatch(re.escape(infra['region']) + r'(?:-[a-z])?', location) is not None,
            'Filestore location/region 불일치')
    require(type(edge['filestore_capacity_gb']) is int and edge['filestore_capacity_gb'] >= 1024, 'Filestore 용량 오류')
    return {
        'projectId': infra['project_id'], 'appEnabled': activate,
        'namespace': app_parts[0], 'replicas': 2, 'images': images,
        'autoscaling': {'enabled': True, 'minReplicas': 2, 'maxReplicas': 6,
                        'targetCPUUtilizationPercentage': 70},
        'revision': release['app_revision'], 'chartVersion': release['version'],
        'registry': infra['artifact_registry']['charts'],
        'serviceAccount': {'name': app_parts[1], 'email': edge['app_service_account']},
        'secret': {'id': infra['secrets']['app_secret_id'], 'refreshInterval': '1m'},
        'eso': {'namespace': eso_parts[0], 'serviceAccount': eso_parts[1],
                'email': infra['secrets']['eso_service_account']},
        'sql': {'instance': infra['sql']['instance_name'],
                'connectionName': infra['sql']['connection_name'], 'database': infra['sql']['database_name']},
        'redis': infra['redis'],
        'filestore': {'ip': infra['filestore']['ip_address'], 'share': infra['filestore']['file_share'],
                      'instance': edge['filestore_instance'], 'location': location,
                      'zone': edge.get('filestore_zone', ''),
                      'capacity': f"{edge['filestore_capacity_gb']}Gi"},
        'gateway': {'hostname': edge['domain'], 'addressName': edge['address_name'],
                    'certificateMap': edge['certificate_map'], 'securityPolicy': edge['security_policy']},
    }


def check_writable_primary(live):
    require(live.get('state') == 'RUNNABLE' and live.get('instanceType') == 'CLOUD_SQL_INSTANCE'
            and not live.get('masterInstanceName'), 'Cloud SQL이 쓰기 가능한 독립 primary 상태가 아닙니다')


def check_prepare_allowed(previous_values):
    require(previous_values.get('appEnabled') is not True,
            '운영 중인 릴리스를 prepare로 덮으면 앱이 삭제됩니다. prepare는 사전 준비에만 사용하세요')


def check_gitops_owner(configmaps, namespace):
    require(not any(item.get('metadata', {}).get('namespace') == namespace and item.get('data', {}).get('owner') == 'argocd'
                    for item in configmaps.get('items', [])),
            'Argo CD가 관리하는 배포입니다. Helm 대신 GitOps values를 변경하세요')


def deployment_commands(values, values_file, chart, context, kubeconfig):
    return [[
        'helm', 'upgrade', '--install', 'emr-dr', chart,
        f"--namespace={values['namespace']}", '--create-namespace',
        f'--kube-context={context}', f'--kubeconfig={kubeconfig}',
        '--values', str(values_file), '--wait', '--timeout=15m', '--history-max=5',
    ], ['kubectl', f'--context={context}', f'--kubeconfig={kubeconfig}',
        '-n', values['namespace'], 'wait', '--for=condition=Ready', 'externalsecret/emr-dr', '--timeout=180s']]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('operation', choices=['export', 'render', 'prepare', 'activate'])
    parser.add_argument('--terraform-output', required=True)
    parser.add_argument('--release')
    parser.add_argument('--values-output', required=True)
    parser.add_argument('--config')
    parser.add_argument('--kubeconfig')
    parser.add_argument('--execute', action='store_true')
    parser.add_argument('--confirm-project')
    parser.add_argument('--confirm-write-authority', action='store_true')
    args = parser.parse_args()
    try:
        outputs = read_json(args.terraform_output)
        if args.operation == 'export':
            require(not args.execute, 'export는 로컬 비민감 파일 생성만 수행합니다')
            write_json(args.values_output, export_inputs(outputs))
            print('Bastion 전달용 비민감 service inputs 생성 완료')
            return 0
        values = build_values(outputs, read_json(args.release), activate=args.operation == 'activate')
        if args.operation == 'render':
            require(not args.execute, 'render는 실행하지 않습니다')
            write_json(args.values_output, values)
            print('비민감 values 생성 완료; appEnabled=false')
            return 0
        config = validate_config(read_config(args.config))
        infra = config['infrastructure']
        require(infra == sanitize_handoff(outputs['handoff']['value']), 'config와 최신 Terraform output이 다릅니다')
        require(values['namespace'] == config['kubernetes']['namespace'], '배포와 smoke의 namespace가 다릅니다')
        require(args.kubeconfig is not None, '격리한 --kubeconfig가 필요합니다')
        chart = f"oci://{values['registry']}/emr-gcp-dr"
        commands = deployment_commands(values, args.values_output, chart, kube_context(config), args.kubeconfig)
        commands[0] += ['--version', values['chartVersion']]
        if not args.execute:
            print(json.dumps({'appEnabled': values['appEnabled'], 'commands': commands,
                              'note': 'execute 전 Cloud SQL 상태 확인; DB 승격·DNS 변경은 수행하지 않음'}, ensure_ascii=False, indent=2))
            return 0
        require(args.confirm_project == values['projectId'], '--confirm-project가 일치해야 합니다')
        require(Path(args.kubeconfig).is_file() and not Path(args.kubeconfig).is_symlink(), '격리된 kubeconfig 파일이 필요합니다')
        owners = run_json(['kubectl', f'--context={kube_context(config)}', f'--kubeconfig={args.kubeconfig}',
                          'get', 'configmap', '-A', '--field-selector=metadata.name=emr-dr-deployment-owner', '-o=json'])
        check_gitops_owner(owners, values['namespace'])
        if not values['appEnabled']:
            flags = [f"--namespace={values['namespace']}", f'--kube-context={kube_context(config)}', f'--kubeconfig={args.kubeconfig}']
            existing = run_json(['helm', 'list', '--all', '--filter=^emr-dr$', '--output=json', *flags])
            if existing:
                previous = run_json(['helm', 'get', 'values', 'emr-dr', '--output=json', *flags])
                check_prepare_allowed(previous or {})
        if values['appEnabled']:
            require(args.confirm_write_authority, 'AWS 쓰기 차단·RPO 확인 후 --confirm-write-authority가 필요합니다')
            live = run_json(['gcloud', 'sql', 'instances', 'describe', values['sql']['instance'],
                             f"--project={values['projectId']}", '--format=json'])
            check_writable_primary(live)
        write_json(args.values_output, values)
        for command in commands:
            run_json(command, expect_json=False)
        print('배포 명령 완료. 외부 HTTPS·핵심 업무 smoke와 DNS 전환은 별도입니다.')
        return 0
    except (ConfigError, CommandError, OSError, KeyError, TypeError) as exc:
        print(f'중단: {exc}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
