#!/usr/bin/env python3
"""Seed Argo CD from AR on the Bastion, or refresh credentials after zero-node standby."""
import argparse
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time

from cluster import base_command, validate_live_cluster
from common import ConfigError, CommandError, kube_context, read_json, read_config, require, run_json, validate_config, write_json
from gitops import build_bundle, check_fresh_credentials, check_gke_version, git_info


def install_plan(outputs, release, config, directory, kubeconfig):
    infra, _ = git_info(outputs)
    bundle = build_bundle(outputs, release)
    eso_namespace = bundle['envs/gcp-dr/values.yaml']['eso']['namespace']
    flags = [f'--kube-context={kube_context(config)}', f'--kubeconfig={kubeconfig}']
    kubectl = ['kubectl', f'--context={kube_context(config)}', f'--kubeconfig={kubeconfig}']
    registry = 'oci://' + infra['artifact_registry']['charts']
    commands = []
    for name, chart_version, namespace, values in [
        ('external-secrets', release['externalSecrets']['version'], eso_namespace, 'platform/gcp/external-secrets/values.yaml'),
        ('argocd', release['argocd']['chartVersion'], 'argocd', 'platform/gcp/argocd/values.yaml'),
    ]:
        chart_name = 'argo-cd' if name == 'argocd' else name
        commands.append(['helm', 'upgrade', '--install', name, f'{registry}/{chart_name}',
                         '--version=' + chart_version, '--namespace=' + namespace, '--create-namespace',
                         '--values', str(Path(directory) / values), '--wait', '--timeout=10m', *flags])
    commands += [kubectl + ['wait', '--for=condition=Established', 'crd/gcraccesstokens.generators.external-secrets.io', '--timeout=120s'],
                 kubectl + ['apply', '-f', str(Path(directory) / 'gcp/bootstrap/repository-access.yaml')],
                 kubectl + ['apply', '-f', str(Path(directory) / 'gcp/bootstrap/projects.yaml')]]
    return commands


def refresh_credentials(kubectl, cloud=run_json, now=None, attempts=30):
    now = int(time.time()) if now is None else now
    for name in ('gitops-source', 'gitops-charts'):
        cloud(kubectl + ['-n', 'argocd', 'annotate', 'externalsecret', name, f'force-sync={now}', '--overwrite'], expect_json=False)
    last_error = None
    template = '-o=go-template={"metadata":{"annotations":{"emr.io/token-expiry":"{{ index .metadata.annotations "emr.io/token-expiry" }}"}}}'
    for attempt in range(attempts):
        try:
            records = [cloud(kubectl + ['-n', 'argocd', 'get', 'secret', name, template]) for name in ('gitops-source', 'gitops-charts')]
            check_fresh_credentials(records, int(time.time()) if attempts > 1 else now)
            return
        except (ConfigError, CommandError) as exc:
            last_error = exc
            if attempt + 1 < attempts:
                time.sleep(10)
    raise ConfigError('Git·OCI 단기 인증 갱신 실패. ESO Ready/이벤트·Workload Identity·IAM을 확인하세요') from last_error


def check_resume_state(root, expected):
    require(root.get('spec', {}).get('source') == expected, '기존 root Application이 다른 GitOps 소스입니다. resume로 덮어쓰지 않습니다')


def registry_login(registry, config_path):
    gcloud, helm = shutil.which('gcloud'), shutil.which('helm')
    require(gcloud and helm, 'Bastion에 gcloud와 helm이 필요합니다')
    token = subprocess.run([gcloud, 'auth', 'print-access-token'], capture_output=True, text=True, check=False, timeout=60)
    require(token.returncode == 0 and bool(token.stdout.strip()), 'Bastion Google 인증 토큰 발급 실패')
    login = subprocess.run([helm, 'registry', 'login', registry.split('/')[0], '--username', 'oauth2accesstoken',
                            '--password-stdin', '--registry-config', str(config_path)],
                           input=token.stdout, capture_output=True, text=True, check=False, timeout=60)
    require(login.returncode == 0, 'Artifact Registry Helm 로그인 실패')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('operation', choices=['install', 'resume'])
    parser.add_argument('--terraform-output', required=True)
    parser.add_argument('--release', required=True)
    parser.add_argument('--config', required=True)
    parser.add_argument('--bundle-dir', required=True)
    parser.add_argument('--kubeconfig', required=True)
    parser.add_argument('--revision', default='main')
    parser.add_argument('--execute', action='store_true')
    parser.add_argument('--confirm-project')
    parser.add_argument('--confirm-gitops-standby', action='store_true')
    parser.add_argument('--adopt-existing-helm', action='store_true')
    args = parser.parse_args()
    try:
        outputs, release = read_json(args.terraform_output), read_json(args.release)
        config = validate_config(read_config(args.config))
        infra, _ = git_info(outputs)
        require(config['infrastructure'] == infra, 'config와 Terraform handoff 불일치')
        expected = build_bundle(outputs, release, args.revision)
        for path, data in expected.items():
            require(read_config(Path(args.bundle_dir) / path) == data, f'생성한 bundle과 입력값 불일치: {path}')
        kubectl = ['kubectl', f'--context={kube_context(config)}', f'--kubeconfig={args.kubeconfig}']
        commands = install_plan(outputs, release, config, args.bundle_dir, args.kubeconfig)
        if not args.execute:
            print(json.dumps({'operation': args.operation, 'install_commands': commands if args.operation == 'install' else [],
                              'next': 'ESO 토큰 유효기간 확인 → root 적용/refresh. DB 승격·DNS 변경 없음'}, ensure_ascii=False, indent=2))
            return 0
        require(args.confirm_project == infra['project_id'], '--confirm-project 불일치')
        require(args.confirm_gitops_standby, 'Git의 appEnabled=false 반영을 확인한 뒤 --confirm-gitops-standby가 필요합니다')
        require(Path(args.kubeconfig).is_file() and not Path(args.kubeconfig).is_symlink(), '전용 kubeconfig 파일이 필요합니다')
        live = run_json(base_command(config, 'describe'))
        validate_live_cluster(config, live)
        check_gke_version(live.get('currentMasterVersion'))
        for pool in live['nodePools']:
            check_gke_version(pool.get('version'))
        if args.operation == 'install':
            crd = run_json(kubectl + ['get', 'crd', 'applications.argoproj.io', '--ignore-not-found', '-o=json'])
            if crd:
                root = run_json(kubectl + ['-n', 'argocd', 'get', 'application', 'gcp-dr-root', '--ignore-not-found', '-o=json'])
                require(not root, '이미 bootstrap된 클러스터입니다. resume 또는 문서의 업그레이드 절차를 사용하세요')
            existing = run_json(['helm', 'list', '--all', '--filter=^emr-dr$', '-o=json', '--namespace=bitcomputer',
                                 f'--kube-context={kube_context(config)}', f'--kubeconfig={args.kubeconfig}'])
            require(not existing or args.adopt_existing_helm, '기존 Helm release가 있습니다. 이름/PV/values diff 검토 후 --adopt-existing-helm이 필요합니다')
            with tempfile.TemporaryDirectory(prefix='gitops-registry-') as temporary:
                registry_config = Path(temporary) / 'config.json'
                registry_login(infra['artifact_registry']['charts'], registry_config)
                for command in commands:
                    if command[0] == 'helm':
                        command += ['--registry-config', str(registry_config)]
                    run_json(command, expect_json=False)
        else:
            root = run_json(kubectl + ['-n', 'argocd', 'get', 'application', 'gcp-dr-root', '-o=json'])
            check_resume_state(root, expected['gcp/bootstrap/root-app.yaml']['spec']['source'])
        refresh_credentials(kubectl)
        if args.operation == 'install':
            run_json(kubectl + ['create', 'namespace', 'bitcomputer', '--dry-run=client', '-o=json'])
            with tempfile.TemporaryDirectory(prefix='gitops-owner-') as temporary:
                path = Path(temporary) / 'owner.json'
                write_json(path, {'apiVersion': 'v1', 'kind': 'List', 'items': [
                    {'apiVersion': 'v1', 'kind': 'Namespace', 'metadata': {'name': 'bitcomputer'}},
                    {'apiVersion': 'v1', 'kind': 'ConfigMap', 'metadata': {'name': 'emr-dr-deployment-owner', 'namespace': 'bitcomputer'}, 'data': {'owner': 'argocd'}},
                ]})
                run_json(kubectl + ['apply', '-f', str(path)], expect_json=False)
            run_json(kubectl + ['apply', '-f', str(Path(args.bundle_dir) / 'gcp/bootstrap/root-app.yaml')], expect_json=False)
        run_json(kubectl + ['-n', 'argocd', 'annotate', 'application', 'gcp-dr-root', 'argocd.argoproj.io/refresh=hard', '--overwrite'], expect_json=False)
        print('Argo CD 초기 적용/인증 갱신 완료. Synced/Healthy·1시간 뒤 토큰 교체·업무 검증은 런북대로 확인하세요.')
        return 0
    except (ConfigError, CommandError, KeyError, TypeError, ValueError, OSError, subprocess.SubprocessError) as exc:
        print(f'중단: {exc}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
