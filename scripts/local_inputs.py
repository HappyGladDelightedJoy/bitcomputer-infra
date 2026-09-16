#!/usr/bin/env python3
"""Local counterpart of the CI deployment inputs. Never plans or applies.

deploy.py is bound to GitHub Actions (main ref, run IDs, a fresh checkout), so local
builds used to hand-edit terraform.tfvars and hand-write context.json. Both went wrong
in practice: an edit landed in a stray file outside the root, and PowerShell wrote
outputs.json as UTF-16. This script builds the same inputs from the same functions CI
uses, so a local plan and a CI plan cannot disagree about what a stage means.

    python scripts/local_inputs.py tfvars --environment prod --stage cluster
    python scripts/local_inputs.py handoff-inputs --environment prod
    python scripts/local_inputs.py check-cluster-config --environment prod

tfvars           deployment/<env>.json + stage flags -> environments/<env>/terraform.tfvars.json
                 Before writing, the live prerequisites of the stage are checked exactly as
                 CI checks them (cluster ACTIVE, OIDC, capability, CodeConnections, ALB).
                 edge finds the controller-owned ALB when --alb-arn is omitted. The MQ general
                 log group is decided here the way CI decides it: an import already recorded in
                 the contract wins, otherwise the mq_general_log_group output is confirmed
                 against CloudWatch. deployment/<env>.json may not name it. --teardown only steps
                 down from the stage in state and keeps the recorded import.
handoff-inputs   terraform output + the stage recorded in state -> build/deploy/outputs.json
                 and context.json, the two files scripts/handoff.py reads. The working tree
                 must be clean, untracked files included: source_sha has to name the code
                 that was applied.
check-cluster-config
                 The rendered eksctl file gets the checks the CI create-cluster job runs,
                 then eksctl create cluster --dry-run.

Requires AWS credentials and `terraform init` with the S3 backend (00-backend.tf) in
environments/<env>.
"""
import argparse
import json
from pathlib import Path
import re
import sys
import time
import uuid

if __package__:
    from .deploy import (CommandFailure, Deployment, DeploymentError, cumulative_flags, require, run_command,
                         write_json)
    from .deploy_contract import STAGES, infer_stage, stage_variables
else:
    from deploy import (CommandFailure, Deployment, DeploymentError, cumulative_flags, require, run_command,
                        write_json)
    from deploy_contract import STAGES, infer_stage, stage_variables

ROOT = Path(__file__).resolve().parents[1]
CLUSTER_TAG = 'elbv2.k8s.aws/cluster'


class LocalInputs(Deployment):
    def __init__(self, root=ROOT, command=run_command, now=time.time, out=sys.stdout):
        super().__init__(root, env={}, command=command, now=now)
        self.out = out

    def say(self, message):
        print(message, file=self.out)

    def retain_failure(self, argv, failure):
        # There is no run to attach diagnostics to. Keep them beside the build output.
        directory = self.build / 'failure-logs'
        directory.mkdir(parents=True, exist_ok=True)
        path = directory / f'{int(self.now())}-{uuid.uuid4().hex}.log'
        path.write_text(json.dumps({'command': argv, 'returncode': failure.returncode,
                                    'stdout': failure.stdout, 'stderr': failure.stderr}, indent=2) + '\n',
                        encoding='utf-8')
        print(f'Command diagnostics: {path}', file=sys.stderr)

    # --- shared -----------------------------------------------------------
    def load(self, environment):
        """Config first, then local prerequisites, then the only credentialed call."""
        self.load_config(environment)
        self.build.mkdir(parents=True, exist_ok=True)
        # validate.py runs init -backend=false. Its .terraform would plan against empty local state.
        require(self.backend_type() == 's3',
                f'environments/{environment} is not initialised with the S3 backend. Copy 00-backend.tf.example '
                f'to 00-backend.tf, fill in <ACCOUNT_ID>, and run terraform init in environments/{environment}')
        # terraform.tfvars.json is the generated file. Anything else Terraform loads on its own is hand-written.
        hand = sorted({path.name for pattern in ('terraform.tfvars', '*.auto.tfvars', '*.auto.tfvars.json')
                       for path in self.tfroot.glob(pattern)})
        require(not hand,
                f'Delete {", ".join(hand)} in environments/{environment}: Terraform loads them together with '
                'terraform.tfvars.json, so a hand-edited value would silently win or lose')
        try:
            caller = self.aws('sts', 'get-caller-identity')
        except CommandFailure:
            raise DeploymentError('AWS credentials are missing or expired; run aws login') from None
        account = caller.get('Account', '')
        require(re.fullmatch(r'\d{12}', account) is not None, 'AWS did not return an account ID')
        self.env['AWS_ACCOUNT_ID'] = account

    def backend_type(self):
        """terraform init records the backend it configured in .terraform/terraform.tfstate."""
        try:
            metadata = json.loads((self.tfroot / '.terraform' / 'terraform.tfstate').read_text(encoding='utf-8'))
            return (metadata.get('backend') or {}).get('type')
        except (OSError, ValueError, AttributeError):
            return None

    def outputs(self):
        raw = json.loads(self.tf('output', '-json') or '{}')
        require(isinstance(raw, dict), 'terraform output returned invalid data')
        return raw, {key: item['value'] for key, item in raw.items()}

    # --- discovery --------------------------------------------------------
    def discover_alb(self, prior):
        """The controller names the ALB with a hash; find it by owner, scheme and VPC."""
        require(bool(prior.get('vpc_id')), 'Edge requires applied foundation state')
        balancers = self.aws('elbv2', 'describe-load-balancers').get('LoadBalancers', [])
        candidates = [lb['LoadBalancerArn'] for lb in balancers
                      if lb.get('Type') == 'application' and lb.get('Scheme') == 'internal'
                      and lb.get('VpcId') == prior['vpc_id']]
        require(bool(candidates), 'No internal ALB in the VPC yet; wait for the Gateway to be programmed')
        tagged = []
        for start in range(0, len(candidates), 20):
            descriptions = self.aws('elbv2', 'describe-tags', '--resource-arns',
                                    *candidates[start:start + 20]).get('TagDescriptions', [])
            tagged += [item['ResourceArn'] for item in descriptions
                       if {'Key': CLUSTER_TAG, 'Value': self.config['cluster_name']} in item.get('Tags', [])]
        require(len(tagged) == 1,
                f'Expected one internal ALB tagged {CLUSTER_TAG}={self.config["cluster_name"]}, found {len(tagged)}')
        return tagged[0]

    # --- tfvars -----------------------------------------------------------
    def tfvars(self, environment, stage, alb_arn='', teardown=False):
        self.load(environment)
        raw, prior = self.outputs()
        if teardown:
            require(stage != 'edge', 'Teardown steps down to delivery or below; edge is never a teardown target')
            contract = prior.get('deployment_contract')
            require(isinstance(contract, dict), 'Teardown needs applied state to step down from; state is empty')
            current = infer_stage(contract)
            require(STAGES.index(stage) <= STAGES.index(current),
                    f'Teardown only steps down: state is at {current}, {stage} is above it')
            # Only the stage flags step down. Dropping the recorded import here would plan the
            # managed log group out of state while the broker it belongs to still exists, and
            # teardown asks AWS nothing, so an unimported group stays unimported.
            values = stage_variables(stage, None, '', self.recorded_mq_log_group(contract))
            self.say(f'TEARDOWN: stage checks skipped; flags step down to {stage}. The plan will delete resources.')
        else:
            if stage == 'edge' and not alb_arn:
                alb_arn = self.discover_alb(prior)
                self.say(f'discovered alb_arn {alb_arn}')
            values = self.readiness(stage, prior, alb_arn)
        variables = self.terraform_variables(values)
        target = self.tfroot / 'terraform.tfvars.json'
        write_json(target, variables)
        flags = ' '.join(f'{key}={str(values[key]).lower()}' for key in sorted(values)
                         if key not in ('alb_arn', 'mq_log_group_name'))
        self.say(f'wrote {target.relative_to(self.root).as_posix()} for stage {stage}: {flags}')
        self.say(self.mq_note(values['mq_log_group_name'], prior, contract if teardown else None))
        return variables

    def mq_note(self, name, prior, teardown_contract=None):
        """The MQ import is the one value that can change while the stage does not."""
        if teardown_contract is not None:
            return (f'the recorded MQ general log group {name} is kept' if name
                    else 'no MQ general log group was ever imported, so the plan leaves it alone')
        if name and self.recorded_mq_log_group(prior.get('deployment_contract')):
            return f'the MQ general log group {name} is already imported; the plan only keeps its retention'
        if name:
            return f'this plan imports the MQ general log group {name}'
        if prior.get('mq_general_log_group'):
            return ('the broker has not created its general log group yet, so this plan does not import it; '
                    'run tfvars again once it exists')
        return 'no MQ broker in state yet, so no general log group to import'

    # --- handoff ----------------------------------------------------------
    def source_sha(self):
        sha = self.command(['git', 'rev-parse', 'HEAD'], cwd=self.root).strip()
        require(re.fullmatch(r'[a-f0-9]{40}', sha) is not None, 'git did not return a commit')
        # Untracked files count: a new .tf that was applied but never committed is not in source_sha either.
        changed = self.command(['git', 'status', '--porcelain'], cwd=self.root).strip()
        require(not changed, 'The working tree has uncommitted changes or untracked files; '
                'source_sha would not name the applied code')
        return sha

    def handoff_inputs(self, environment):
        self.load(environment)
        raw, prior = self.outputs()
        contract = prior.get('deployment_contract')
        require(isinstance(contract, dict), 'State has no deployment_contract; apply foundation first')
        stage = infer_stage(contract)
        variables = self.readiness(stage, prior, discover_mq=False)
        require(all(contract.get(key) == value for key, value in cumulative_flags(variables).items()),
                'State flags are not cumulative for their stage; finish the apply first')
        context = dict(**self.identity(), stage=stage, account_id=self.env['AWS_ACCOUNT_ID'],
                       source_sha=self.source_sha(), plan_run_id=None)
        write_json(self.build / 'outputs.json', raw)
        write_json(self.build / 'context.json', context)
        self.say(f'wrote build/deploy/outputs.json and context.json for stage {stage} at {context["source_sha"][:12]}')
        return context

    # --- eksctl -----------------------------------------------------------
    def check_cluster_config(self, environment, path=None):
        import yaml

        self.load_config(environment)
        # eksctl runs from the repository root, so a path relative to this shell must be made absolute first.
        path = Path(path).resolve() if path else self.root / 'build' / 'handoff' / f'cluster-{environment}.yaml'
        require(path.is_file(), f'{path} is missing; run scripts/handoff.py first')
        config = yaml.safe_load(path.read_text(encoding='utf-8'))
        require(isinstance(config, dict), f'{path} is not a mapping')
        require('REPLACE' not in json.dumps(config),
                'Cluster configuration still contains REPLACE markers; render it from Terraform outputs')
        metadata = config.get('metadata') or {}
        require(metadata.get('name') == self.config['cluster_name'],
                f'metadata.name must be {self.config["cluster_name"]}')
        require(metadata.get('region') == self.config['region'], f'metadata.region must be {self.config["region"]}')
        private = config.get('privateCluster') or {}
        require(private.get('enabled') is True, 'privateCluster.enabled must remain true')
        require(private.get('skipEndpointCreation') is True, 'privateCluster.skipEndpointCreation must remain true')
        subnets = ((config.get('vpc') or {}).get('subnets') or {}).get('private')
        require(isinstance(subnets, dict) and len(subnets) == 3, 'Exactly three private subnets are required')
        self.command(['eksctl', 'create', 'cluster', '--config-file', str(path), '--dry-run'], cwd=self.root)
        self.say(f'{path.name}: template checks passed and eksctl --dry-run accepted it')


def main(argv=None, inputs=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest='action', required=True)
    tfvars = sub.add_parser('tfvars', help='Write terraform.tfvars.json for a stage')
    tfvars.add_argument('--environment', required=True, choices=('dev', 'prod'))
    tfvars.add_argument('--stage', required=True, choices=STAGES)
    tfvars.add_argument('--alb-arn', default='', help='edge only; discovered when omitted')
    tfvars.add_argument('--teardown', action='store_true',
                        help='Step flags down to or below the stage in state; skips stage checks and '
                             'keeps the recorded MQ import')
    handoff = sub.add_parser('handoff-inputs', help='Write build/deploy/outputs.json and context.json')
    handoff.add_argument('--environment', required=True, choices=('dev', 'prod'))
    check = sub.add_parser('check-cluster-config', help='Check the rendered eksctl file and dry-run it')
    check.add_argument('--environment', required=True, choices=('dev', 'prod'))
    check.add_argument('--config', default=None)
    args = parser.parse_args(argv)
    inputs = inputs or LocalInputs()
    try:
        if args.action == 'tfvars':
            require(args.stage == 'edge' or not args.alb_arn, 'ALB ARN is only accepted for edge')
            require(not (args.teardown and args.alb_arn), 'Teardown does not take an ALB ARN')
            inputs.tfvars(args.environment, args.stage, args.alb_arn, teardown=args.teardown)
        elif args.action == 'handoff-inputs':
            inputs.handoff_inputs(args.environment)
        else:
            inputs.check_cluster_config(args.environment, args.config)
    except CommandFailure as exc:
        print(f'{exc}. See the diagnostics file above.', file=sys.stderr)
        return 1
    except (DeploymentError, ValueError) as exc:
        print(f'Local inputs failed: {exc}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
