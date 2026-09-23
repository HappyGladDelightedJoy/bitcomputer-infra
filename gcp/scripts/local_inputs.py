"""Local Terraform phases and handoff, following AWS scripts/local_inputs.py."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import uuid

from common import read_config, read_json, write_config, write_json
from handoff import build_config
from local_contract import STAGES, check_forward, require, review_plan, sql_phase, stage_variables
from operations_inputs import validate

ROOT = Path(__file__).resolve().parents[2]


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def source_digest(root):
    files = sorted(p for p in (root / 'gcp').rglob('*')
                   if p.is_file() and p.suffix in ('.py', '.tf', '.hcl', '.yaml')
                   and not any(x in p.parts for x in ('.terraform', 'build', '__pycache__'))
                   and p.name not in ('00-backend.tf', 'backend.hcl') and '.local.' not in p.name)
    return hashlib.sha256('\n'.join(f'{p.relative_to(root).as_posix()}:{digest(p)}' for p in files).encode()).hexdigest()


def register(path, profile, files, backend_prefix='gcp/dr'):
    profile = Path(profile).resolve()
    validate(read_json(profile))
    paths = [Path(p).resolve() for p in files]
    require(paths and len(paths) == len(set(paths)) and all(p.is_file() for p in paths),
            '중복 없는 기존 입력 파일을 적용 순서대로 등록하세요')
    require(backend_prefix == 'gcp/dr', '운영 DR state prefix는 gcp/dr입니다')
    write_json(path, {'schema_version': 1, 'profile': str(profile),
                      'var_files': [str(p) for p in paths], 'backend_prefix': backend_prefix})


class LocalInputs:
    def __init__(self, config, root=ROOT, command=None):
        self.root = Path(root).resolve()
        self.path = Path(config).resolve()
        self.config = read_json(self.path)
        require(self.config.get('schema_version') == 1, '운영 설정 schema_version 오류')
        self.profile_path = Path(self.config['profile'])
        self.profile = validate(read_json(self.profile_path))
        self.project = self.profile['project_id']
        self.region = self.profile['region']
        self.name = self.profile['name']
        self.tfroot = self.root / 'gcp/environments/dr'
        self.files = [Path(p).resolve() for p in self.config['var_files']]
        require(self.files and len(self.files) == len(set(self.files)) and all(p.is_file() for p in self.files),
                '등록된 입력 파일이 없거나 중복되었습니다')
        require(self.config['backend_prefix'] == 'gcp/dr', '다른 state prefix는 지원하지 않습니다')
        unexpected = [p for pattern in ('*.auto.tfvars', '*.auto.tfvars.json', 'terraform.tfvars', 'terraform.tfvars.json')
                      for p in self.tfroot.glob(pattern) if p.resolve() not in self.files]
        require(not unexpected, '자동으로 읽히는 tfvars도 모두 등록해야 합니다: ' + ', '.join(p.name for p in unexpected))
        self.work = self.root / 'build/gcp-local'
        self.work.mkdir(parents=True, exist_ok=True)
        self.command = command or self._command

    def _command(self, argv):
        executable = shutil.which(argv[0])
        require(executable is not None, f'{argv[0]}를 PATH에서 찾지 못했습니다')
        env = {k: v for k, v in os.environ.items() if not k.startswith(('TF_VAR_', 'TF_CLI_ARGS', 'TF_LOG'))}
        env.update(TF_INPUT='0', CHECKPOINT_DISABLE='1', PYTHONUTF8='1')
        operation = next((arg for arg in argv[1:] if not str(arg).startswith('-')), None)
        # apply와 IAP 작업은 콘솔을 직접 사용합니다.
        iap = argv[:3] in (['gcloud', 'compute', 'scp'], ['gcloud', 'compute', 'ssh'])
        if (argv[0] == 'terraform' and operation == 'apply') or iap:
            result = subprocess.run([executable, *map(str, argv[1:])], cwd=self.root,
                                    env=env, timeout=7200)
            if result.returncode:
                raise ValueError(f'{argv[0]} {operation} 실패 (exit {result.returncode}). 위 터미널 오류를 확인하세요')
            return ''
        result = subprocess.run([executable, *map(str, argv[1:])], cwd=self.root, env=env,
                                capture_output=True, encoding='utf-8-sig', errors='replace', timeout=7200)
        if result.returncode:
            log = self.work / f'failure-{uuid.uuid4().hex}.log'
            write_json(log, {'command': argv, 'returncode': result.returncode,
                             'stdout': result.stdout, 'stderr': result.stderr})
            raise ValueError(f'{argv[0]} 실패. 비공개 진단 파일: {log}')
        return result.stdout

    def tf(self, *args):
        return self.command(['terraform', f'-chdir={self.tfroot}', *map(str, args)])

    def cloud(self, *args):
        return json.loads(self.command(['gcloud', *args, f'--project={self.project}', '--format=json']))

    def backend(self):
        data = read_json(self.tfroot / '.terraform/terraform.tfstate').get('backend') or {}
        config = data.get('config') or {}
        require(data.get('type') == 'gcs' and config.get('bucket') == self.profile['state_bucket_name']
                and config.get('prefix', '').rstrip('/') == self.config['backend_prefix'],
                '초기화된 backend가 등록한 GCS bucket/prefix와 다릅니다. 자동 migration은 하지 않습니다')

    def init(self):
        metadata = self.tfroot / '.terraform/terraform.tfstate'
        if metadata.exists():
            self.backend()
        backend = self.tfroot / '00-backend.tf'
        if not backend.exists():
            backend.write_text('terraform {\n  backend "gcs" {}\n}\n', encoding='utf-8')
        self.tf('init', '-input=false', '-lockfile=readonly',
                '-backend-config=bucket=' + self.profile['state_bucket_name'],
                '-backend-config=prefix=' + self.config['backend_prefix'])
        self.backend()
        print('GCS backend 초기화 완료; 기존 state 이동 없음')

    def outputs(self):
        self.backend()
        outputs = json.loads(self.tf('output', '-json'))
        info = (outputs.get('handoff') or {}).get('value') or {}
        require(info.get('project_id') == self.project and info.get('region') == self.region
                and info.get('cluster_name') == self.profile['cluster_name'], 'GCP state identity 불일치 또는 Pilot Light 미구축')
        require(info.get('sql') and info.get('dms'), 'SQL·DMS가 있는 Pilot Light state가 필요합니다')
        return outputs

    def phase(self, outputs):
        info = outputs['handoff']['value']
        instance = info['sql']['instance_name']
        live = self.cloud('sql', 'instances', 'describe', instance)
        require(live.get('name') == instance, '조회된 SQL instance가 다릅니다')
        phase = sql_phase(live)
        # A never-started destination is also a primary. Require completed promotion,
        # not merely the absence of a master field. No AWS reachability check.
        if phase == 'PROMOTED':
            job = self.cloud('database-migration', 'migration-jobs', 'describe',
                             f'{self.name}-continuous', f'--region={self.region}')
            require(job.get('state') == 'COMPLETED', 'DMS 수동 승격 완료를 먼저 확인하세요')
        return phase

    def flags(self, stage, outputs):
        phase = self.phase(outputs)
        values = stage_variables(stage, phase)
        values.update(service_domain=self.profile['service_domain'],
                      bastion_image=self.profile['dynamic']['bastion_image'])
        contract = (outputs.get('deployment_contract') or {}).get('value')
        if contract:
            check_forward(contract, values)
        else:
            info = outputs['handoff']['value']
            edge = (outputs.get('service_handoff') or {}).get('value') or {}
            git = (outputs.get('gitops_handoff') or {}).get('value') or {}
            check_forward(dict(bastion_enabled=bool(info.get('bastion')), redis_enabled=bool(info.get('redis')),
                               filestore_enabled=bool(info.get('filestore')), edge_enabled=bool(edge.get('address')),
                               gitops_repository_enabled=git.get('repository_enabled', False),
                               enable_workload_identity_bindings=edge.get('workload_identity_enabled', False)), values)
        if stage != 'connection':
            connection = self.cloud('developer-connect', 'connections', 'describe',
                                    f'{self.name}-github', f'--location={self.region}')
            require(connection.get('installationState', {}).get('stage') == 'COMPLETE',
                    'Developer Connect의 GitHub 설치 승인을 먼저 완료하세요')
        if values['enable_workload_identity_bindings']:
            cluster = self.cloud('container', 'clusters', 'describe', self.profile['cluster_name'], f'--region={self.region}')
            info = outputs['handoff']['value']
            require(cluster.get('status') == 'RUNNING'
                    and cluster.get('workloadIdentityConfig', {}).get('workloadPool') == f'{self.project}.svc.id.goog',
                    'GKE RUNNING/Workload Identity pool 생성이 필요합니다')
            from cluster import matches_resource
            require(all(matches_resource(cluster.get(key), info[key]) for key in ('network', 'subnetwork')),
                    'GKE가 현재 state의 VPC/subnet에 속하지 않습니다')
        return values

    def fingerprints(self):
        return {str(p): digest(p) for p in [self.path, self.profile_path, *self.files]}

    def plan(self, stage):
        inputs_before = self.fingerprints()
        source_before = source_digest(self.root)
        outputs = self.outputs()
        values = self.flags(stage, outputs)
        folder = self.work / (datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S') + '-' + uuid.uuid4().hex[:8])
        folder.mkdir()
        overlay = folder / 'stage.tfvars.json'
        write_json(overlay, values)
        plan = folder / 'plan.tfplan'
        self.tf('plan', '-input=false', '-lock-timeout=60s',
                *[f'-var-file={p}' for p in self.files], f'-var-file={overlay}', f'-out={plan}')
        data = json.loads(self.tf('show', '-json', plan))
        require(inputs_before == self.fingerprints() and source_before == source_digest(self.root),
                'plan 실행 중 코드·입력이 변경되었습니다. 새 plan이 필요합니다')
        summary = review_plan(data, stage, values['dms_lifecycle_phase'], self.project, self.name, self.region)
        write_json(folder / 'review.json', {'stage': stage, 'changes': summary})
        write_json(folder / 'manifest.json', {'stage': stage, 'phase': values['dms_lifecycle_phase'],
                                            'plan_hash': digest(plan), 'source_hash': source_before,
                                            'inputs': inputs_before, 'project_id': self.project})
        print(json.dumps({'plan_directory': str(folder), 'stage': stage, 'changes': summary}, ensure_ascii=False, indent=2))
        return folder

    def apply(self, folder, confirm):
        require(confirm == self.project, '--confirm-project가 필요합니다')
        folder = Path(folder).resolve()
        manifest = read_json(folder / 'manifest.json')
        plan = folder / 'plan.tfplan'
        require(manifest.get('project_id') == self.project and manifest['plan_hash'] == digest(plan)
                and manifest['source_hash'] == source_digest(self.root) and manifest['inputs'] == self.fingerprints(),
                '검토 후 코드·입력·plan이 변경되었습니다. 새 plan을 검토하세요')
        flags = self.flags(manifest['stage'], self.outputs())
        require(flags['dms_lifecycle_phase'] == manifest['phase'], 'plan 이후 SQL 역할 변경. 새 plan이 필요합니다')
        data = json.loads(self.tf('show', '-json', plan))
        review_plan(data, manifest['stage'], manifest['phase'], self.project, self.name, self.region)
        self.tf('apply', '-input=false', '-lock-timeout=60s', plan)
        print('저장된 plan 적용 완료. 다음 단계는 최신 output을 다시 조회합니다')

    def handoff(self, directory):
        from service import export_inputs
        from gitops import git_info
        outputs = self.outputs()
        profile = self.profile
        template = read_config(self.root / 'gcp/gke/cluster-dr.yaml')
        template.update(project_id=self.project, region=self.region)
        template['cluster']['name'] = profile['cluster_name']
        template['cluster']['provisioning']['version'] = profile['dynamic']['gke_version']
        template['cluster']['node_locations'] = [self.region + '-' + zone for zone in ('a', 'b', 'c')]
        config = build_config(outputs, template)
        directory = Path(directory)
        write_config(directory / 'cluster-dr.yaml', config)
        # Do not send complete Terraform outputs/state/credentials to the Bastion.
        selected = export_inputs(outputs)
        if ((outputs.get('gitops_handoff') or {}).get('value') or {}).get('workload_identity_enabled'):
            _, git = git_info(outputs)
            fields = ('project_id', 'project_number', 'region', 'connection', 'repository', 'repository_url', 'repository_enabled',
                      'proxy_url', 'service_account', 'ksa', 'workload_identity_enabled')
            selected['gitops_handoff'] = {'value': {key: git[key] for key in fields}}
        write_json(directory / 'outputs.json', selected)
        print(f'비민감 handoff 생성: {directory}')

    def git_proxy(self, execute=False, confirm=None):
        from git_connection import validate_connection
        outputs = self.outputs()
        info = (outputs.get('gitops_handoff') or {}).get('value') or {}
        require(info.get('repository_enabled'), 'standby apply로 저장소 link를 먼저 생성하세요')
        if execute:
            require(confirm == self.project, '--confirm-project가 필요합니다')
            self.cloud('developer-connect', 'connections', 'update', info['connection'],
                       f'--location={self.region}', '--git-proxy-config-enabled', '--quiet')
        connection = self.cloud('developer-connect', 'connections', 'describe', info['connection'],
                                f'--location={self.region}')
        repository = self.cloud('developer-connect', 'connections', 'git-repository-links', 'describe',
                                info['repository'], f"--connection={info['connection']}", f'--location={self.region}')
        validate_connection(info, connection, repository)
        print('GitHub 승인·저장소 link·Git proxy 확인 완료')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', default=str(ROOT / 'gcp/deployment/local.json'))
    sub = parser.add_subparsers(dest='action', required=True)
    setup = sub.add_parser('register')
    setup.add_argument('--profile', default=str(ROOT / 'gcp/deployment/operations-inputs.json'))
    setup.add_argument('--var-file', action='append', required=True)
    sub.add_parser('init')
    sub.add_parser('status')
    proxy = sub.add_parser('git-proxy')
    proxy.add_argument('--execute', action='store_true')
    proxy.add_argument('--confirm-project')
    plan = sub.add_parser('plan')
    plan.add_argument('--stage', choices=STAGES, required=True)
    apply = sub.add_parser('apply')
    apply.add_argument('--plan-dir', required=True)
    apply.add_argument('--confirm-project', required=True)
    handoff = sub.add_parser('handoff-inputs')
    handoff.add_argument('--out', required=True)
    args = parser.parse_args()
    try:
        if args.action == 'register':
            register(args.config, args.profile, args.var_file)
            print('입력 파일 경로·순서 등록 완료. 비밀값 복사 없음')
            return 0
        operator = LocalInputs(args.config)
        if args.action == 'init':
            operator.init()
        elif args.action == 'status':
            outputs = operator.outputs()
            print(json.dumps({'project': operator.project, 'sql_phase': operator.phase(outputs),
                              'contract': (outputs.get('deployment_contract') or {}).get('value'),
                              'certificate': (outputs.get('certificate_handoff') or {}).get('value')}, ensure_ascii=False))
        elif args.action == 'git-proxy':
            operator.git_proxy(args.execute, args.confirm_project)
        elif args.action == 'plan':
            operator.plan(args.stage)
        elif args.action == 'apply':
            operator.apply(args.plan_dir, args.confirm_project)
        else:
            operator.handoff(args.out)
        return 0
    except (ValueError, KeyError, OSError, TypeError, subprocess.SubprocessError) as exc:
        print(f'중단: {exc}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
