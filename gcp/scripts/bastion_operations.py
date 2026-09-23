"""Transport reviewed GCP handoff over IAP, like the AWS SSM bootstrap helper."""
import argparse
import base64
import hashlib
import json
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import sys
import tarfile
import uuid

from common import read_config, read_json, validate_config, write_config, yaml_module
from gitops import build_bundle
from local_contract import require
from local_inputs import LocalInputs, ROOT


def checked_release(value):
    require(isinstance(value, dict) and set(value) == {'version', 'app_revision', 'redis_tls_compatible',
            'images', 'gke_version', 'externalSecrets', 'argocd'}, 'release에는 정해진 비민감 필드만 허용됩니다')
    for key, fields in {'images': {'frontend', 'springBoot', 'sqlProxy'},
                        'externalSecrets': {'version', 'image'},
                        'argocd': {'chartVersion', 'version', 'image', 'redisImage'}}.items():
        require(isinstance(value[key], dict) and set(value[key]) == fields,
                f'release.{key}: 정해진 비민감 필드만 허용됩니다')
    return value


def remote_commands(operation, project, revision=None):
    require(operation in ('cluster', 'bootstrap', 'resume', 'smoke', 'files'), '지원하지 않는 Bastion 작업')
    require(re.fullmatch(r'[a-z][a-z0-9-]{4,28}[a-z0-9]', project), 'project ID 형식 오류')
    flags = ['--config', 'cluster-dr.yaml', '--execute', '--confirm-project', project]
    if operation == 'files':
        return [['python3', 'scripts/file_prepare.py', *flags]]
    credentials = ['python3', 'scripts/cluster.py', 'credentials', *flags, '--kubeconfig', 'dr.kubeconfig']
    if operation == 'cluster':
        return [['python3', 'scripts/cluster.py', 'create', *flags],
                ['python3', 'scripts/cluster.py', 'reconcile-scaling', *flags], credentials,
                ['python3', 'scripts/smoke.py', '--mode', 'platform', *flags, '--kubeconfig', 'dr.kubeconfig']]
    wait = ['python3', 'scripts/wait_sync.py', '--config', 'cluster-dr.yaml', '--kubeconfig', 'dr.kubeconfig']
    if revision is not None:
        require(re.fullmatch(r'[0-9a-f]{40}', revision), '검토 Git revision 형식 오류')
        wait += ['--revision', revision]
    if operation == 'smoke':
        return [credentials, wait, ['python3', 'scripts/smoke.py', '--mode', 'active', *flags, '--kubeconfig', 'dr.kubeconfig'],
                ['python3', 'scripts/service_health.py', 'cluster', '--config', 'cluster-dr.yaml', '--kubeconfig', 'dr.kubeconfig']]
    return [credentials, ['python3', 'scripts/gitops_bootstrap.py', 'install' if operation == 'bootstrap' else 'resume',
                          *flags, '--terraform-output', 'outputs.json', '--release', 'release.json',
                          '--bundle-dir', 'gitops', '--kubeconfig', 'dr.kubeconfig', '--confirm-gitops-standby'], wait]


def transport_commands(config, archive, checksum, operation):
    info = config['infrastructure']
    bastion = info['bastion']
    require(re.fullmatch(r'[0-9a-f]{64}', checksum), 'bundle checksum 오류')
    remote_commands(operation, info['project_id'])
    filename = f'emr-dr-{checksum}.tgz'
    directory = f'emr-dr-{checksum}'
    flags = [f"--project={info['project_id']}", f"--zone={bastion['zone']}", '--tunnel-through-iap', '--quiet']
    script = ('set -eu; umask 077; cd "$HOME"; '
              f"printf '%s  %s\\n' {checksum} {filename} | sha256sum -c -; "
              f'mkdir -p {directory}; tar -xzf {filename} -C {directory}; '
              f'cd {directory}; sh run.sh')
    return [['gcloud', 'compute', 'scp', str(archive), f"{bastion['name']}:{filename}", *flags],
            ['gcloud', 'compute', 'ssh', bastion['name'], *flags, '--command', script]]


def verify_gitops(operator, bundle, revision, outputs):
    require(re.fullmatch(r'[0-9a-f]{40}', revision or ''), '검토·병합한 GitOps main SHA가 필요합니다')
    info = outputs['gitops_handoff']['value']
    match = re.fullmatch(r'https://github.com/([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)\.git', info['repository_url'])
    require(match is not None, 'GitOps는 명시적인 GitHub 저장소 URL이어야 합니다')
    repo = match[1]
    operator.git_proxy()
    current_outputs = operator.outputs()
    current_info = (current_outputs.get('gitops_handoff') or {}).get('value') or {}
    require(all(current_info.get(key) == value for key, value in info.items()),
            'handoff 생성 후 GitOps 연결 정보가 변경되었습니다')
    current = json.loads(operator.command(['gh', 'api', f'repos/{repo}/git/ref/heads/main']))
    require(current['object']['sha'] == revision, '검토 후 GitOps main 변경. 최신 변경을 검토하세요')
    for path, expected in bundle.items():
        record = json.loads(operator.command(['gh', 'api', f'repos/{repo}/contents/{path}?ref={revision}']))
        require(record.get('type') == 'file' and record.get('encoding') == 'base64', 'GitOps 파일 응답 오류')
        text = base64.b64decode(record['content']).decode('utf-8')
        require(yaml_module().safe_load(text) == expected, f'검토한 GitOps 설정과 생성값 불일치: {path}')


def pack(root, directory, operation, project, revision=None):
    payload = directory / 'payload'
    payload.mkdir()
    for name in ('cluster-dr.yaml', 'outputs.json', 'release.json'):
        source = directory / name
        if source.exists():
            require(not source.is_symlink(), 'symlink는 전달할 수 없습니다')
            shutil.copyfile(source, payload / name)
    scripts = payload / 'scripts'
    scripts.mkdir()
    for source in (root / 'gcp/scripts').glob('*.py'):
        require(not source.is_symlink(), '스크립트 symlink는 전달할 수 없습니다')
        shutil.copyfile(source, scripts / source.name)
    if (directory / 'gitops').exists():
        shutil.copytree(directory / 'gitops', payload / 'gitops')
    (payload / 'run.sh').write_text('set -eu\nexport PYTHONUTF8=1\nexport PYTHONUNBUFFERED=1\n' +
                                   '\n'.join(shlex.join(cmd) for cmd in remote_commands(operation, project, revision)) + '\n',
                                   encoding='utf-8', newline='\n')
    archive = directory / 'bundle.tgz'
    with tarfile.open(archive, 'w:gz') as stream:
        for path in sorted(payload.rglob('*')):
            if path.is_file():
                require(not path.is_symlink(), 'symlink는 전달할 수 없습니다')
                stream.add(path, arcname=path.relative_to(payload).as_posix(), recursive=False)
    return archive, hashlib.sha256(archive.read_bytes()).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('operation', choices=('cluster', 'bootstrap', 'resume', 'smoke', 'files', 'render', 'render-active'))
    parser.add_argument('--config', default=str(ROOT / 'gcp/deployment/local.json'))
    parser.add_argument('--release')
    parser.add_argument('--reviewed-gitops-sha')
    parser.add_argument('--execute', action='store_true')
    parser.add_argument('--confirm-project')
    parser.add_argument('--confirm-write-authority', action='store_true')
    args = parser.parse_args()
    try:
        operator = LocalInputs(args.config)
        if args.execute:
            require(args.confirm_project == operator.project and args.operation != 'render', '실행 대상 프로젝트 확인이 필요합니다')
        directory = operator.work / ('handoff-' + uuid.uuid4().hex[:12])
        operator.handoff(directory)
        config = validate_config(read_config(directory / 'cluster-dr.yaml'))
        outputs = read_json(directory / 'outputs.json')
        if args.operation in ('render', 'render-active', 'bootstrap', 'resume'):
            require(args.release is not None, '검증한 --release 파일이 필요합니다')
            release = checked_release(read_json(args.release))
            require(release.get('gke_version') == config['cluster']['provisioning']['version'], 'release와 GKE 생성 버전 불일치')
            bundle = build_bundle(outputs, release)
            if args.operation == 'render-active':
                require(args.confirm_project == operator.project and args.confirm_write_authority,
                        'AWS 쓰기 통제·RPO 판단 후 write authority를 확인하세요')
                require(operator.phase(operator.outputs()) == 'PROMOTED', '실제 DMS 승격 완료가 필요합니다')
                require(outputs['handoff']['value']['sql']['role'] == 'primary',
                        'delivery plan/apply로 Terraform의 primary 설정을 먼저 반영하세요')
                value = bundle['envs/gcp-dr/values.yaml']
                value['appEnabled'] = True
                bundle = {'envs/gcp-dr/values.yaml': value}
            for path, value in bundle.items():
                write_config(directory / 'gitops' / path, value)
            from common import write_json
            write_json(directory / 'release.json', release)
            if args.operation in ('render', 'render-active'):
                print(f'GitOps 검토용 파일: {directory / "gitops"}. push/PR/merge는 수행하지 않았습니다')
                return 0
            if args.execute:
                verify_gitops(operator, bundle, args.reviewed_gitops_sha, outputs)
        archive, checksum = pack(operator.root, directory, args.operation, operator.project, args.reviewed_gitops_sha)
        commands = transport_commands(config, archive, checksum, args.operation)
        if not args.execute:
            print(json.dumps({'commands': commands, 'remote_commands': remote_commands(args.operation, operator.project, args.reviewed_gitops_sha)},
                             ensure_ascii=False, indent=2))
            return 0
        for command in commands:
            operator.command(command)
        if args.operation == 'smoke':
            from service_health import http_check
            http_check(operator)
        print(f'{args.operation}: IAP 전달·Bastion 명령 완료. 업무 검증·DB 승격·DNS 전환은 별도입니다')
        return 0
    except (ValueError, KeyError, TypeError, OSError, subprocess.SubprocessError) as exc:
        print(f'중단: {exc}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
