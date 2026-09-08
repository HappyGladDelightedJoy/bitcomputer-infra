#!/usr/bin/env python3
"""Apply the three generated bootstrap objects to the cluster through the Bastion.

Runbook step 14. The cluster endpoint is private, so kubectl cannot run from a
runner; the Bastion runs it over SSM. The Bastion role is a cluster admin, which
is what makes this step worth bounding:

* The workflow reaches this only after the two-person approval on a reviewed
  main commit, the same gate an apply passes.
* Only the manifests this repository rendered from Terraform outputs are sent,
  and every document is matched against an allow list of exactly three objects
  before anything leaves the runner. A fourth document, a different name, or a
  different namespace stops the run.

Restricting the SSM document would buy nothing here: the workflow already holds
the Terraform role, which can rewrite any document it wants. The approval, the
main-only trust policy, and the allow list below are the controls that matter.

Applying is idempotent - a second run reports the same three objects unchanged.
"""
import argparse
import base64
import json
import os
from pathlib import Path
import re
import string
import subprocess
import sys
import time

import yaml

ROOT = Path(__file__).resolve().parents[1]
NAMESPACE = 'argocd'
TERMINAL = {'Success', 'Cancelled', 'TimedOut', 'Failed'}

# (apiVersion, kind, namespace, name). Nothing else may be applied by CI.
ALLOWED = {
    ('v1', 'Secret', NAMESPACE, 'in-cluster'),
    ('argoproj.io/v1alpha1', 'AppProject', NAMESPACE, 'default'),
    ('argoproj.io/v1alpha1', 'Application', NAMESPACE, 'root'),
}
FILES = ('bootstrap-cluster.yaml', 'bootstrap-appproject.yaml', 'bootstrap-root-app.yaml')

# The cluster Secret must exist before root, and the AppProject before any
# Application that names it, so the documents are sent in file order.
REMOTE = string.Template('''set -eu
export HOME=/root
export PATH=/usr/local/bin:$$PATH
aws eks update-kubeconfig --region $region --name $cluster >/dev/null
printf '%s' '$payload' | base64 -d > /tmp/bootstrap.yaml
kubectl apply -f /tmp/bootstrap.yaml
rm -f /tmp/bootstrap.yaml
kubectl -n $namespace get secret in-cluster -o jsonpath='present secret {.metadata.name}{"\\n"}'
kubectl -n $namespace get appproject default -o jsonpath='present appproject {.metadata.name}{"\\n"}'
kubectl -n $namespace get application root -o jsonpath='present application {.metadata.name}{"\\n"}'
''')


class BootstrapError(ValueError):
    pass


def require(condition, message):
    if not condition:
        raise BootstrapError(message)


def run_command(argv):
    env = os.environ.copy()
    env.update(AWS_PAGER='', AWS_EC2_METADATA_DISABLED='true')
    try:
        result = subprocess.run(argv, env=env, check=True, capture_output=True, text=True, encoding='utf-8')
    except subprocess.CalledProcessError as exc:
        raise BootstrapError(f'{Path(argv[0]).name} {" ".join(argv[1:3])} failed with exit {exc.returncode}') from None
    except OSError as exc:
        raise BootstrapError(f'{Path(argv[0]).name} could not be started: {exc}') from None
    return result.stdout


class Bootstrap:
    def __init__(self, environment='prod', root=ROOT, command=run_command,
                 sleep=time.sleep, out=sys.stdout):
        self.root = Path(root).resolve()
        self._command = command
        self.sleep = sleep
        self.out = out
        path = self.root / 'deployment' / f'{environment}.json'
        require(path.is_file(), f'Environment configuration is missing: {environment}.json')
        config = json.loads(path.read_text(encoding='utf-8'))
        for key in ('region', 'cluster_name'):
            require(bool(config.get(key)), f'Missing environment input: {key}')
        self.environment = environment
        self.region = config['region']
        self.cluster = config['cluster_name']
        self.prefix = f"{config.get('project_name', 'emr-platform')}-{environment}"

    def aws(self, service, operation, *args):
        output = self._command(['aws', service, operation, '--region', self.region, '--output', 'json', *args])
        try:
            return json.loads(output or '{}')
        except ValueError as exc:
            raise BootstrapError(f'AWS {service} {operation} returned invalid data') from exc

    def documents(self, handoff):
        """Read the rendered manifests and refuse anything outside the allow list."""
        directory = self.root / handoff
        require(directory.is_dir(), f'Rendered handoff directory is missing: {handoff}')
        texts = []
        for name in FILES:
            path = directory / name
            require(path.is_file() and not path.is_symlink(), f'Rendered manifest is missing: {name}')
            text = path.read_text(encoding='utf-8')
            loaded = list(yaml.safe_load_all(text))
            require(len(loaded) == 1, f'{name} must hold exactly one document')
            document = loaded[0]
            require(isinstance(document, dict), f'{name} is not a Kubernetes object')
            metadata = document.get('metadata') or {}
            identity = (document.get('apiVersion'), document.get('kind'),
                        metadata.get('namespace'), metadata.get('name'))
            require(identity in ALLOWED, f'{name} is not an allowed bootstrap object: {identity}')
            texts.append(text)
            print(f'ok  {identity[1].lower()} {identity[3]}', file=self.out)
        return '---\n'.join(texts)

    def bastion(self):
        reservations = self.aws('ec2', 'describe-instances',
                                '--filters', f'Name=tag:Name,Values={self.prefix}-bastion',
                                'Name=instance-state-name,Values=running').get('Reservations', [])
        instances = [instance for reservation in reservations for instance in reservation.get('Instances', [])]
        require(len(instances) == 1, f'Expected exactly one running Bastion, found {len(instances)}')
        return instances[0]['InstanceId']

    def send(self, instance, payload):
        script = REMOTE.substitute(region=self.region, cluster=self.cluster,
                                   namespace=NAMESPACE, payload=payload)
        command = self.aws('ssm', 'send-command', '--instance-ids', instance,
                           '--document-name', 'AWS-RunShellScript',
                           '--comment', f'bootstrap {self.environment}',
                           '--parameters', json.dumps({'commands': script.splitlines()})).get('Command', {})
        identifier = command.get('CommandId', '')
        require(identifier, 'SSM did not return a command id')
        invocation = {}
        for _ in range(60):
            self.sleep(5)
            invocation = self.aws('ssm', 'get-command-invocation', '--command-id', identifier,
                                  '--instance-id', instance)
            if invocation.get('Status') in TERMINAL:
                break
        else:
            raise BootstrapError('The Bastion command did not finish within five minutes')
        status = invocation.get('Status')
        require(status == 'Success',
                f'The Bastion command ended as {status}; open that SSM invocation for the reason. '
                'A permission error here usually means the Bastion access entry is not a cluster admin.')
        return invocation.get('StandardOutputContent', '')

    def confirm(self, output):
        present = {line.split()[1] for line in output.splitlines()
                   if line.startswith('present ') and len(line.split()) >= 3}
        missing = {'secret', 'appproject', 'application'} - present
        require(not missing, 'Applied, but these were not readable afterwards: ' + ', '.join(sorted(missing)))
        print('\nok  in-cluster secret, default AppProject and root Application are present', file=self.out)
        print('Argo CD now discovers argocd/ from git. Watch the first sync before calling this done.', file=self.out)

    def run(self, handoff='build/handoff'):
        payload = base64.b64encode(self.documents(handoff).encode('utf-8')).decode('ascii')
        require(re.fullmatch(r'[A-Za-z0-9+/=]+', payload) is not None, 'Encoded payload is malformed')
        instance = self.bastion()
        print(f'\nsending {len(payload)} encoded bytes to {instance}', file=self.out)
        self.confirm(self.send(instance, payload))
        return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description='Apply the generated bootstrap objects through the Bastion')
    parser.add_argument('--environment', default='prod', choices=('dev', 'prod'))
    parser.add_argument('--handoff', default='build/handoff', help='Directory holding the rendered manifests')
    args = parser.parse_args(argv)
    try:
        return Bootstrap(args.environment).run(args.handoff)
    except BootstrapError as exc:
        print(f'::error::{exc}', file=sys.stderr)
        return 2


if __name__ == '__main__':
    sys.exit(main())
