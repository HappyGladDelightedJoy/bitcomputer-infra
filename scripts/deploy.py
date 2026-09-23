#!/usr/bin/env python3
"""Main-only Terraform saved-plan deployment. Never print raw process output.

AWS credentials are acquired by the workflow after guard(). Only the external
command boundary is injectable, so offline tests execute the real orchestration.
"""
import argparse
import hashlib
import html
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time
import traceback
import uuid

if __package__:
    from .deploy_contract import (CONTROLLED_VARIABLES, STAGES, STAGE_FLAGS, infer_stage, review_actions,
                                  stage_variables)
else:
    from deploy_contract import (CONTROLLED_VARIABLES, STAGES, STAGE_FLAGS, infer_stage, review_actions,
                                 stage_variables)

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = '.github/workflows/infra.yml'
PLAN_FILES = ('plan.tfplan', 'review.txt')
TTL_SECONDS = 24 * 60 * 60


class DeploymentError(ValueError):
    pass


class CommandFailure(DeploymentError):
    """A sanitized public error with privately retained command diagnostics."""
    def __init__(self, name, returncode, stdout='', stderr=''):
        super().__init__(f'{name} command failed (exit {returncode}); raw output withheld')
        self.returncode = returncode
        self.stdout = stdout or ''
        self.stderr = stderr or ''


def require(condition, message):
    if not condition:
        raise DeploymentError(message)


def write_json(path, value):
    path.write_text(json.dumps(value, indent=2, sort_keys=True) + '\n', encoding='utf-8')


def cumulative_flags(variables):
    """What a finished apply must already have recorded. The MQ import lands one apply later."""
    return {key: value for key, value in variables.items() if key != 'mq_log_group_name'}


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run_command(argv, cwd=None):
    env = os.environ.copy()
    # No ambient flags, variable overrides, debug logs, or alternative AWS files.
    for key in list(env):
        if key.startswith(('TF_VAR_', 'TF_CLI_ARGS', 'TF_LOG')):
            env.pop(key)
    env.update(TF_IN_AUTOMATION='1', TF_INPUT='0', AWS_PAGER='',
               CHECKPOINT_DISABLE='1', AWS_EC2_METADATA_DISABLED='true')
    try:
        result = subprocess.run(argv, cwd=cwd, env=env, text=True, encoding='utf-8',
                                capture_output=True, check=True)
    except subprocess.CalledProcessError as exc:
        raise CommandFailure(Path(argv[0]).name, exc.returncode, exc.stdout, exc.stderr) from exc
    except OSError as exc:
        raise CommandFailure(Path(argv[0]).name, 1, stderr=str(exc)) from exc
    return result.stdout


class Deployment:
    def __init__(self, root=ROOT, env=None, command=run_command, now=time.time):
        self.root = Path(root).resolve()
        self.env = dict(os.environ if env is None else env)
        self._command = command
        self.now = now
        self.build = self.root / 'build/deploy'

    def command(self, argv, cwd=None):
        try:
            return self._command(argv, cwd=cwd)
        except CommandFailure as exc:
            try:
                self.retain_failure(argv, exc)
            except Exception:
                # Failure reporting must never replace the command's failure.
                print('Private diagnostics could not be retained; original command failure preserved.', file=sys.stderr)
            raise

    def retain_failure(self, argv, failure):
        directory = self.build / 'failure-logs'
        directory.mkdir(parents=True, exist_ok=True, mode=0o700)
        path = directory / f'{int(self.now())}-{uuid.uuid4().hex}.log'
        # Restrict access at creation on the Linux CI runner. Never echo this body.
        with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600),
                       'w', encoding='utf-8') as stream:
            json.dump({'command': argv, 'returncode': failure.returncode,
                       'stdout': failure.stdout, 'stderr': failure.stderr}, stream, indent=2)
            stream.write('\n')
        key = self.prefix(self.env['GITHUB_RUN_ID'], self.env['GITHUB_RUN_ATTEMPT']) + 'failure-logs/' + path.name
        try:
            # Call the raw command boundary once: an auth/S3 failure here must not
            # recursively generate another diagnostic upload or a plan manifest.
            self._command(['aws', 's3api', 'put-object', '--region', self.backend['region'],
                           '--output', 'json', '--bucket', self.backend['bucket'], '--key', key,
                           '--body', str(path), '--server-side-encryption', 'AES256',
                           '--expected-bucket-owner', self.env['AWS_ACCOUNT_ID'],
                           '--cli-connect-timeout', '5', '--cli-read-timeout', '15'], cwd=self.root)
        except Exception:
            print(f'Private diagnostics upload unavailable; local private file: {path}', file=sys.stderr)
        else:
            print(f"Private failure diagnostics: s3://{self.backend['bucket']}/{key}", file=sys.stderr)

    def guard(self, environment):
        require(self.env.get('GITHUB_REF') == 'refs/heads/release', 'Deployment requires release')
        require(environment in ('dev', 'prod'), 'Unknown environment')
        for key in ('AWS_ACCOUNT_ID', 'TF_STATE_BUCKET', 'TF_STATE_REGION', 'GITHUB_REPOSITORY',
                    'GITHUB_SHA', 'GITHUB_RUN_ID', 'GITHUB_RUN_ATTEMPT', 'GH_TOKEN'):
            require(bool(self.env.get(key)), f'Missing configuration: {key}')
        patterns = {
            'AWS_ACCOUNT_ID': r'\d{12}', 'TF_STATE_BUCKET': r'[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]',
            'TF_STATE_REGION': r'[a-z]{2}(?:-[a-z]+)+-\d',
            'GITHUB_REPOSITORY': r'[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+',
            'GITHUB_SHA': r'[a-f0-9]{40}', 'GITHUB_RUN_ID': r'[1-9]\d*',
            'GITHUB_RUN_ATTEMPT': r'[1-9]\d*',
        }
        for key, pattern in patterns.items():
            require(re.fullmatch(pattern, self.env[key]) is not None, f'Invalid configuration: {key}')
        self.load_config(environment)
        self.backend = dict(bucket=self.env['TF_STATE_BUCKET'], key=f'{environment}/main/terraform.tfstate',
                            region=self.env['TF_STATE_REGION'], encrypt=True, use_lockfile=True)
        # CI creates this backend only in a fresh checkout. Never migrate state.
        forbidden = ['.terraform', 'terraform.tfstate*', '*.tfvars', '*.tfvars.json']
        require(not any(list(self.tfroot.glob(pattern)) for pattern in forbidden),
                'Existing local state, backend data, or variable files require a fresh checkout')
        for tf in self.tfroot.glob('*.tf'):
            require(not re.search(r'\bbackend\s+"', tf.read_text(encoding='utf-8')),
                    'Existing backend configuration requires a fresh checkout')
        require(not (self.tfroot / '00-backend.tf').exists(), 'Existing backend configuration')
        self.build.mkdir(parents=True, exist_ok=True)

    def load_config(self, environment):
        """Read and check deployment/<env>.json. CI's guard and scripts/local_inputs.py share it."""
        require(environment in ('dev', 'prod'), 'Unknown environment')
        self.environment = environment
        self.tfroot = self.root / 'environments' / environment
        require(self.tfroot.is_dir(), 'Environment root is missing')
        path = self.root / 'deployment' / f'{environment}.json'
        require(path.is_file(), 'Environment configuration is missing')
        try:
            self.config = json.loads(path.read_text(encoding='utf-8'))
        except (ValueError, OSError) as exc:
            raise DeploymentError('Invalid environment configuration') from exc
        require(isinstance(self.config, dict), 'Environment configuration must be an object')
        owned = sorted(set(self.config).intersection(CONTROLLED_VARIABLES))
        require(not owned, f'deployment/{environment}.json sets variables the deployment scripts own: '
                           f'{", ".join(owned)}. Delete these keys; plan and apply derive them from state and AWS.')
        require(self.config.get('environment') == environment, 'Configuration environment does not match root')
        for key in ('region', 'cluster_name', 'vpc_cidr', 'private_app_subnet_cidrs', 'private_data_subnet_cidrs'):
            require(bool(self.config.get(key)), f'Missing environment input: {key}')
        self.config.setdefault('project_name', 'emr-platform')
        declarations = self.tfroot / 'variables.tf'
        if declarations.is_file():
            names = set(re.findall(r'^variable\s+"([a-zA-Z0-9_]+)"',
                                   declarations.read_text(encoding='utf-8'), re.MULTILINE))
            # 루트 변수 이름은 eks_cluster_name 이다(main 통합 #22). 배포 계약과 이 스크립트는
            # cluster_name 을 그대로 쓰고, Terraform 에 넘길 때만 이름을 바꾼다.
            require(set(self.config) - {'cluster_name'} <= names and 'eks_cluster_name' in names,
                    'Unknown environment input')
        for key in ('project_name', 'cluster_name'):
            require(re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_-]*', self.config[key]) is not None,
                    f'Invalid environment input: {key}')
        require(re.fullmatch(r'[a-z]{2}(?:-[a-z]+)+-\d', self.config['region']) is not None,
                'Invalid environment region')

    def aws(self, service, operation, *args, state_region=False, outfile=None):
        argv = ['aws', service, operation, '--region',
                self.backend['region'] if state_region else self.config['region'], '--output', 'json', *args]
        if outfile is not None:
            argv.append(str(outfile))
        try:
            result = self.command(argv, cwd=self.root)
            return json.loads(result or '{}')
        except CommandFailure:
            raise
        except (KeyError, ValueError) as exc:
            raise DeploymentError(f'AWS {service} {operation} failed or returned invalid data') from exc

    def tf(self, *args):
        return self.command(['terraform', f'-chdir={self.tfroot}', *args], cwd=self.root)

    def get_object(self, key, path):
        return self.aws('s3api', 'get-object', '--bucket', self.backend['bucket'], '--key', key,
                        '--expected-bucket-owner', self.env['AWS_ACCOUNT_ID'], state_region=True, outfile=path)

    def check_account(self):
        caller = self.aws('sts', 'get-caller-identity')
        require(caller.get('Account') == self.env['AWS_ACCOUNT_ID'], 'AWS account mismatch')
        self.aws('s3api', 'head-bucket', '--bucket', self.backend['bucket'],
                 '--expected-bucket-owner', self.env['AWS_ACCOUNT_ID'], state_region=True)

    def read_state(self):
        # A successful listing with no exact key is empty state. Access/transport
        # failures propagate; they must never start a new foundation deployment.
        listing = self.aws('s3api', 'list-objects-v2', '--bucket', self.backend['bucket'],
                           '--prefix', self.backend['key'], '--max-keys', '1',
                           '--expected-bucket-owner', self.env['AWS_ACCOUNT_ID'], state_region=True)
        if not any(item['Key'] == self.backend['key'] for item in listing.get('Contents', [])):
            return {}
        path = self.build / 'prior.tfstate'
        self.get_object(self.backend['key'], path)
        state = json.loads(path.read_text(encoding='utf-8'))
        require(state.get('version') == 4 and isinstance(state.get('outputs'), dict), 'Invalid remote state')
        return {key: item['value'] for key, item in state['outputs'].items()}

    def identity(self):
        return {key: self.config[key] for key in ('environment', 'project_name', 'region', 'cluster_name')}

    def discover_mq_log_group(self, prior):
        """Amazon MQ creates its general log group itself; return its name once it exists."""
        name = prior.get('mq_general_log_group') or ''
        if not name:
            return ''
        groups = self.aws('logs', 'describe-log-groups', '--log-group-name-prefix', name).get('logGroups', [])
        return name if any(group.get('logGroupName') == name for group in groups) else ''

    def recorded_mq_log_group(self, contract):
        """What an applied plan already imported. A listing that misses the group never undoes it."""
        recorded = (contract or {}).get('mq_log_group_name', '')
        require(isinstance(recorded, str), 'Invalid MQ log group name in state')
        return recorded

    def mq_log_group(self, contract, prior, discover=True):
        """The broker names the group, so no commit can carry it; both sides derive it here."""
        recorded = self.recorded_mq_log_group(contract)
        current = prior.get('mq_general_log_group') or ''
        # A replaced broker writes elsewhere; the managed group would fail the module precondition.
        require(not recorded or not current or recorded == current,
                f'State manages the MQ log group {recorded}, but the broker in state now writes to '
                f'{current}. The broker was replaced: remove module.data.aws_cloudwatch_log_group.'
                'mq_general[0] from state, then run this again so the new group is imported.')
        if recorded or not discover:
            return recorded
        return self.discover_mq_log_group(prior)

    def readiness(self, stage, prior, alb_arn='', discover_mq=True):
        contract = prior.get('deployment_contract')
        if contract is not None:
            require(isinstance(contract, dict), 'Invalid deployment contract')
            require(all(contract.get(key) == value for key, value in self.identity().items()),
                    'Remote state deployment identity mismatch')
            require(all(type(contract.get(flag)) is bool for flag in STAGE_FLAGS), 'Invalid phase flags in state')
        if stage == 'edge' and not alb_arn and contract:
            alb_arn = contract.get('alb_arn', '')
        values = stage_variables(stage, infer_stage(contract), alb_arn,
                                 self.mq_log_group(contract, prior, discover_mq))
        expected_cluster = f"arn:aws:eks:{self.config['region']}:{self.env['AWS_ACCOUNT_ID']}:cluster/{self.config['cluster_name']}"
        if prior:
            require(prior.get('argocd_cluster_arn') == expected_cluster and bool(prior.get('vpc_id')),
                    'Remote state cluster/account/VPC identity is missing or mismatched')
        if stage == 'foundation':
            require(not self.config.get('enable_app_s3_access', False), 'App S3 access requires the cluster phase')
            return values
        require(bool(prior.get('vpc_id')), 'Later phases require successfully applied foundation state')
        cluster = self.aws('eks', 'describe-cluster', '--name', self.config['cluster_name']).get('cluster', {})
        require(cluster.get('status') == 'ACTIVE' and cluster.get('name') == self.config['cluster_name']
                and cluster.get('arn') == expected_cluster
                and cluster.get('resourcesVpcConfig', {}).get('vpcId') == prior['vpc_id'],
                'EKS must be ACTIVE with the expected cluster identity and VPC')
        issuer = cluster.get('identity', {}).get('oidc', {}).get('issuer', '')
        require(re.fullmatch(r'https://oidc\.eks\.' + re.escape(self.config['region']) +
                             r'\.amazonaws\.com/id/[A-Za-z0-9]+', issuer) is not None, 'EKS OIDC issuer is missing or invalid')
        oidc_arn = f"arn:aws:iam::{self.env['AWS_ACCOUNT_ID']}:oidc-provider/{issuer[8:]}"
        oidc = self.aws('iam', 'get-open-id-connect-provider', '--open-id-connect-provider-arn', oidc_arn)
        require(oidc.get('Url', '').removeprefix('https://') == issuer[8:]
                and 'sts.amazonaws.com' in oidc.get('ClientIDList', []), 'OIDC provider does not match EKS/STS')
        if stage in ('delivery', 'edge'):
            role = prior.get('argocd_capability_role_arn', '')
            require(role.startswith(f"arn:aws:iam::{self.env['AWS_ACCOUNT_ID']}:role/"), 'Capability role is missing or mismatched')
            capability = self.aws('eks', 'describe-capability', '--cluster-name', self.config['cluster_name'],
                                  '--capability-name', 'argocd').get('capability', {})
            require(capability.get('type') == 'ARGOCD' and capability.get('status') == 'ACTIVE'
                    and capability.get('roleArn') == role, 'Argo CD capability is not ready or its role mismatches')
            access = self.aws('eks', 'describe-access-entry', '--cluster-name', self.config['cluster_name'],
                              '--principal-arn', role).get('accessEntry', {})
            require(access.get('clusterName') == self.config['cluster_name'] and access.get('principalArn') == role,
                    'Argo CD access entry is missing or mismatched')
            connection_arn = prior.get('argocd_connection_arn', '')
            require(connection_arn.startswith(f"arn:aws:codeconnections:{self.config['region']}:{self.env['AWS_ACCOUNT_ID']}:connection/"),
                    'CodeConnections ARN is missing or mismatched')
            connection = self.aws('codeconnections', 'get-connection', '--connection-arn', connection_arn).get('Connection', {})
            require(connection.get('ConnectionArn') == connection_arn and connection.get('ConnectionStatus') == 'AVAILABLE',
                    'CodeConnections must currently be AVAILABLE')
        if stage == 'edge':
            prefix = f"arn:aws:elasticloadbalancing:{self.config['region']}:{self.env['AWS_ACCOUNT_ID']}:loadbalancer/app/"
            require(alb_arn.startswith(prefix), 'ALB account, region or type mismatch')
            lbs = self.aws('elbv2', 'describe-load-balancers', '--load-balancer-arns', alb_arn).get('LoadBalancers', [])
            require(len(lbs) == 1, 'Expected one ALB')
            lb = lbs[0]
            require(lb.get('LoadBalancerArn') == alb_arn and lb.get('Type') == 'application'
                    and lb.get('Scheme') == 'internal' and lb.get('State', {}).get('Code') == 'active'
                    and lb.get('VpcId') == prior['vpc_id'], 'ALB must be active, internal, and in the expected VPC')
        return values

    def init_backend(self):
        fields = '\n'.join(f'    {key} = {json.dumps(value)}' for key, value in self.backend.items())
        (self.tfroot / '00-backend.tf').write_text('terraform {\n  backend "s3" {\n' + fields + '\n  }\n}\n', encoding='utf-8')
        self.tf('init', '-input=false', '-reconfigure', '-lockfile=readonly', '-no-color')

    def prefix(self, run_id, attempt):
        for value in (run_id, attempt):
            require(re.fullmatch(r'[1-9]\d*', str(value)) is not None, 'Invalid saved plan selector')
        return f'pipeline/{self.environment}/{run_id}/{attempt}/'

    def terraform_variables(self, variables):
        # 배포 계약은 cluster_name 을 쓰고 루트 변수 이름은 eks_cluster_name 이다(#22).
        # 이름을 바꾸는 곳은 여기 하나다 - plan 을 쓸 때와 검사할 때가 갈리면
        # 저장된 plan 이 계약과 다르다는 오탐이 난다.
        merged = {**self.config, **variables}
        merged['eks_cluster_name'] = merged.pop('cluster_name')
        # enable_sanitized_edge_logs 는 사람이 검토한 뒤 켜는 옵트인이라 계약(stage_variables)이
        # 아니라 deployment/<env>.json 이 값을 들고 있다. CloudFront 없는 단계로 내려가면
        # (철거로 delivery 이하로 내리거나 foundation 부터 올라가는 도중) variables.tf 의
        # 유효성 검사(enable_observability_pipeline && enable_cloudfront)에 걸리므로 여기서 함께 끈다.
        # plan 을 만들 때와 저장된 plan 을 검사할 때가 같은 함수를 쓰므로 CI 와 로컬이 갈리지 않는다.
        if not merged.get('enable_cloudfront'):
            merged['enable_sanitized_edge_logs'] = False
        return merged

    def inspect_plan(self, path, variables):
        decoded = json.loads(self.tf('show', '-json', str(path)))
        actual = decoded.get('variables', {})
        require(all(key in actual and actual[key].get('value') == value
                    for key, value in self.terraform_variables(variables).items()),
                'Saved binary variables do not match the deployment configuration and stage')
        try:
            return review_actions(decoded)
        except ValueError as exc:
            # The refusal names an address and its actions, both already published in
            # the plan summary. Re-raise so the message survives the fail-closed handler.
            raise DeploymentError(str(exc)) from exc

    def plan(self, environment, stage, alb_arn=''):
        self.guard(environment)
        require(stage in STAGES, 'Invalid stage')
        require(stage == 'edge' or not alb_arn, 'ALB ARN is only accepted for edge')
        self.check_account()
        prior = self.read_state()
        variables = self.readiness(stage, prior, alb_arn)
        write_json(self.build / 'variables.tfvars.json', self.terraform_variables(variables))
        self.init_backend()
        plan_path = self.build / 'plan.tfplan'
        self.tf('plan', '-input=false', '-lock-timeout=5m', '-no-color',
                f'-var-file={self.build / "variables.tfvars.json"}', f'-out={plan_path}')
        actions = self.inspect_plan(plan_path, variables)
        (self.build / 'review.txt').write_text(self.tf('show', '-no-color', str(plan_path)), encoding='utf-8')
        created = int(self.now())
        manifest = dict(schema_version=1, mode='plan', repository=self.env['GITHUB_REPOSITORY'],
                        workflow=WORKFLOW, source_sha=self.env['GITHUB_SHA'],
                        plan_run_id=self.env['GITHUB_RUN_ID'], plan_run_attempt=self.env['GITHUB_RUN_ATTEMPT'],
                        environment=environment, stage=stage, backend=self.backend, account_id=self.env['AWS_ACCOUNT_ID'],
                        identity=self.identity(), variables=variables, created_at=created, expires_at=created + TTL_SECONDS,
                        hashes={name: digest(self.build / name) for name in PLAN_FILES})
        write_json(self.build / 'manifest.json', manifest)
        prefix = self.prefix(manifest['plan_run_id'], manifest['plan_run_attempt'])
        # Manifest is written last; incomplete upload cannot become an applicable plan.
        for name in (*PLAN_FILES, 'manifest.json'):
            self.aws('s3api', 'put-object', '--bucket', self.backend['bucket'], '--key', prefix + name,
                     '--body', str(self.build / name), '--server-side-encryption', 'AES256',
                     '--expected-bucket-owner', self.env['AWS_ACCOUNT_ID'], state_region=True)
        location = f"s3://{self.backend['bucket']}/{prefix}review.txt"
        summary = 'Terraform plan (resource addresses/actions only)\n\n'
        summary += '\n'.join(f"- {html.escape(row['address'])}: {', '.join(row['actions'])}" for row in actions)
        summary += f'\n\nFull private review: `{location}`\nExpires in 24 hours.\n'
        print(summary)
        if self.env.get('GITHUB_STEP_SUMMARY'):
            with open(self.env['GITHUB_STEP_SUMMARY'], 'a', encoding='utf-8') as stream:
                stream.write(summary)
        return manifest

    def verify_origin(self, run_id, attempt):
        prefix = self.prefix(run_id, attempt)
        endpoint = f'/repos/{self.env["GITHUB_REPOSITORY"]}/actions/runs/{run_id}/attempts/{attempt}'
        run = json.loads(self.command(['gh', 'api', endpoint], cwd=self.root))
        expected = dict(id=int(run_id), run_attempt=int(attempt), path=WORKFLOW, event='workflow_dispatch',
                        head_branch='release', head_sha=self.env['GITHUB_SHA'], status='completed', conclusion='success')
        require(all(run.get(key) == value for key, value in expected.items())
                and run.get('repository', {}).get('full_name') == self.env['GITHUB_REPOSITORY'],
                'Saved plan must originate from a successful matching main workflow run and attempt')
        return prefix

    def verify_manifest(self, manifest, run_id, attempt):
        expected = dict(schema_version=1, mode='plan', repository=self.env['GITHUB_REPOSITORY'], workflow=WORKFLOW,
                        source_sha=self.env['GITHUB_SHA'], plan_run_id=str(run_id), plan_run_attempt=str(attempt),
                        environment=self.environment, backend=self.backend, account_id=self.env['AWS_ACCOUNT_ID'],
                        identity=self.identity())
        require(all(manifest.get(key) == value for key, value in expected.items()), 'Saved plan manifest binding mismatch')
        created, expires = manifest.get('created_at'), manifest.get('expires_at')
        require(type(created) is int and type(expires) is int and expires - created == TTL_SECONDS
                and created <= self.now() < expires, 'Saved plan expired or has invalid timestamps')
        require(manifest.get('stage') in STAGES, 'Invalid saved stage')
        values = manifest.get('variables', {})
        require(values == stage_variables(manifest['stage'], None, values.get('alb_arn', ''),
                                          values.get('mq_log_group_name', '')), 'Invalid saved stage variables')
        require(set(manifest.get('hashes', {})) == set(PLAN_FILES), 'Missing saved plan file hashes')
        for name, checksum in manifest['hashes'].items():
            require(isinstance(checksum, str) and re.fullmatch('[a-f0-9]{64}', checksum) is not None,
                    'Invalid saved plan hash')

    def export(self, environment):
        """Read current state for handoff recovery, never plan or apply it."""
        self.guard(environment)
        self.check_account()
        prior = self.read_state()
        contract = prior.get('deployment_contract')
        require(isinstance(contract, dict), 'Export requires existing state with a deployment_contract')
        stage = infer_stage(contract)
        variables = self.readiness(stage, prior, discover_mq=False)
        require(all(contract.get(key) == value for key, value in cumulative_flags(variables).items()),
                'Export requires consistent cumulative deployment flags')
        self.init_backend()
        raw_outputs = json.loads(self.tf('output', '-json'))
        actual = {key: item['value'] for key, item in raw_outputs.items()}
        require(actual.get('deployment_contract') == contract,
                'State changed while exporting; retry from a fresh checkout')
        self.readiness(stage, actual, discover_mq=False)
        context = dict(**self.identity(), stage=stage, account_id=self.env['AWS_ACCOUNT_ID'],
                       source_sha=self.env['GITHUB_SHA'], plan_run_id=None)
        write_json(self.build / 'outputs.json', raw_outputs)
        write_json(self.build / 'context.json', context)
        print('Current-state export ready. Generator commit is not proof this commit applied the state.')
        return context

    def apply(self, environment, run_id, attempt):
        self.guard(environment)
        prefix = self.verify_origin(run_id, attempt)
        self.check_account()
        self.get_object(prefix + 'manifest.json', self.build / 'manifest.json')
        manifest = json.loads((self.build / 'manifest.json').read_text(encoding='utf-8'))
        self.verify_manifest(manifest, run_id, attempt)
        for name in PLAN_FILES:
            self.get_object(prefix + name, self.build / name)
            require(digest(self.build / name) == manifest['hashes'][name], 'Saved plan file hash mismatch')
        prior = self.read_state()
        self.readiness(manifest['stage'], prior, manifest['variables']['alb_arn'], discover_mq=False)
        self.init_backend()
        # Recheck the decoded binary's action policy; never create a fresh plan.
        self.inspect_plan(self.build / 'plan.tfplan', manifest['variables'])
        self.verify_manifest(manifest, run_id, attempt)
        self.tf('apply', '-input=false', '-lock-timeout=5m', '-no-color', str(self.build / 'plan.tfplan'))
        raw_outputs = json.loads(self.tf('output', '-json'))
        write_json(self.build / 'outputs.json', raw_outputs)
        context = dict(**self.identity(), stage=manifest['stage'], account_id=self.env['AWS_ACCOUNT_ID'],
                       source_sha=manifest['source_sha'], plan_run_id=str(run_id))
        write_json(self.build / 'context.json', context)
        print('Saved plan applied. Local output/context files are ready for handoff rendering.')
        return context


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('guard', 'plan', 'apply', 'export'))
    parser.add_argument('--environment', required=True, choices=('dev', 'prod'))
    parser.add_argument('--stage', choices=STAGES)
    parser.add_argument('--alb-arn', default='')
    parser.add_argument('--plan-run-id', default='')
    parser.add_argument('--plan-run-attempt', default='')
    parser.add_argument('--check-only', action='store_true', help='Validate inputs before acquiring AWS credentials')
    args = parser.parse_args(argv)
    deploy = Deployment()
    if args.action == 'guard':
        deploy.guard(args.environment)
    elif args.action == 'plan':
        require(bool(args.stage), 'Plan requires a stage')
        require(not args.plan_run_id and not args.plan_run_attempt, 'Plan cannot select another run')
        require(args.stage == 'edge' or not args.alb_arn, 'ALB ARN is only accepted for edge')
        if args.check_only:
            deploy.guard(args.environment)
        else:
            deploy.plan(args.environment, args.stage, args.alb_arn)
    elif args.action == 'export':
        require(not args.stage and not args.alb_arn and not args.plan_run_id and not args.plan_run_attempt,
                'Export infers current state; stage, ALB and run selectors are forbidden')
        if args.check_only:
            deploy.guard(args.environment)
        else:
            deploy.export(args.environment)
    else:
        require(not args.stage and not args.alb_arn, 'Apply uses the stage and ALB from the saved plan')
        for selector in (args.plan_run_id, args.plan_run_attempt):
            require(re.fullmatch(r'[1-9]\d*', selector) is not None, 'Apply requires a valid run ID and attempt')
        if args.check_only:
            deploy.guard(args.environment)
        else:
            deploy.apply(args.environment, args.plan_run_id, args.plan_run_attempt)


if __name__ == '__main__':
    try:
        main()
    except CommandFailure as exc:
        print(str(exc), file=sys.stderr)
        sys.exit(exc.returncode if exc.returncode > 0 else 1)
    except DeploymentError as exc:
        print(str(exc), file=sys.stderr)
        sys.exit(1)
    except (ValueError, KeyError, TypeError, OSError) as exc:
        # Avoid leaking raw remote state, raw plan values or untrusted JSON. The
        # exception type and the last frame of our own traceback name neither, and
        # without them this message says only that something went wrong.
        frame = traceback.extract_tb(exc.__traceback__)[-1]
        origin = f'{Path(frame.filename).name}:{frame.lineno}'
        print(f'Deployment failed closed at {origin} ({type(exc).__name__}). '
              'Check inputs, run binding, private plan files and prerequisites.', file=sys.stderr)
        sys.exit(1)
