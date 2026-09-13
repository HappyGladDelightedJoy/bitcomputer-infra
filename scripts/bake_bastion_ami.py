#!/usr/bin/env python3
"""Bake the Bastion AMI with the bootstrap Image Builder pipeline and print its ID.

The pipeline lives in 00-bootstrap so the AMI survives a prod teardown. Terraform
does not hold the AMI; prod pins the ID printed here in deployment/prod.json.

    python scripts/bake_bastion_ami.py            # start a build and wait
    python scripts/bake_bastion_ami.py --latest   # newest AVAILABLE image, no build

Before printing, the AMI itself is checked: available, owned by this account, and
every EBS snapshot encrypted with the AWS managed key alias/aws/ebs. A snapshot on
a customer managed key is refused - prod's keys go to pending deletion at every
teardown, and an AMI on one of them cannot boot the next build.
"""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import uuid

PIPELINE = 'emr-platform-bastion'
# Image Builder image states. Anything else is still moving.
TERMINAL = {'AVAILABLE', 'FAILED', 'CANCELLED', 'DEPRECATED', 'DISABLED', 'DELETED'}


class BakeError(ValueError):
    pass


def require(condition, message):
    if not condition:
        raise BakeError(message)


def run_command(argv):
    env = os.environ.copy()
    env.update(AWS_PAGER='')
    try:
        result = subprocess.run(argv, env=env, check=True, capture_output=True, text=True, encoding='utf-8')
    except subprocess.CalledProcessError as exc:
        detail = (exc.stderr or '').strip().splitlines()
        raise BakeError(f'{Path(argv[0]).name} {" ".join(argv[1:3])} failed with exit {exc.returncode}'
                        + (f': {detail[-1]}' if detail else '')) from None
    except OSError as exc:
        raise BakeError(f'{Path(argv[0]).name} could not be started: {exc}') from None
    return result.stdout


class Bake:
    def __init__(self, region, pipeline=PIPELINE, command=run_command, sleep=time.sleep,
                 now=time.monotonic, out=sys.stdout, poll_seconds=30):
        self.region = region
        self.pipeline = pipeline
        self.command = command
        self.sleep = sleep
        self.now = now
        self.out = out
        self.poll_seconds = poll_seconds

    def aws(self, service, operation, *args):
        text = self.command(['aws', service, operation, *args, '--region', self.region, '--output', 'json'])
        return json.loads(text) if text.strip() else {}

    def pipeline_arn(self):
        found = self.aws('imagebuilder', 'list-image-pipelines',
                         '--filters', f'name=name,values={self.pipeline}').get('imagePipelineList', [])
        found = [item for item in found if item.get('name') == self.pipeline]
        require(len(found) == 1, f'Expected one Image Builder pipeline named {self.pipeline}, found {len(found)}; '
                                 'apply 00-bootstrap first')
        return found[0]['arn']

    def start(self, pipeline_arn):
        started = self.aws('imagebuilder', 'start-image-pipeline-execution',
                           '--image-pipeline-arn', pipeline_arn, '--client-token', str(uuid.uuid4()))
        arn = started.get('imageBuildVersionArn', '')
        require(arn.startswith('arn:'), 'Image Builder did not return a build ARN')
        print(f'build started {arn}', file=self.out, flush=True)
        return arn

    def latest(self, pipeline_arn):
        images = self.aws('imagebuilder', 'list-image-pipeline-images',
                          '--image-pipeline-arn', pipeline_arn).get('imageSummaryList', [])
        ready = [item for item in images if item.get('state', {}).get('status') == 'AVAILABLE']
        require(ready, f'Pipeline {self.pipeline} has no AVAILABLE image; run without --latest to bake one')
        return max(ready, key=lambda item: item.get('dateCreated', ''))['arn']

    def wait(self, build_arn, timeout_minutes):
        deadline = self.now() + timeout_minutes * 60
        last = None
        while True:
            image = self.aws('imagebuilder', 'get-image', '--image-build-version-arn', build_arn).get('image', {})
            state = image.get('state', {})
            status = state.get('status', '')
            if status != last:
                print(f'status {status}', file=self.out, flush=True)
                last = status
            if status in TERMINAL:
                require(status == 'AVAILABLE',
                        f'Image build ended as {status}: {state.get("reason", "no reason given")}')
                return image
            require(self.now() < deadline, f'Image build still {status} after {timeout_minutes} minutes; '
                                           f'it keeps running in Image Builder - rerun with --latest later')
            self.sleep(self.poll_seconds)

    def ami_id(self, image):
        amis = [ami for ami in image.get('outputResources', {}).get('amis', []) if ami.get('region') == self.region]
        require(len(amis) == 1, f'Expected one AMI in {self.region}, found {len(amis)}')
        return amis[0]['image']

    def verify(self, ami):
        account = self.aws('sts', 'get-caller-identity')['Account']
        images = self.aws('ec2', 'describe-images', '--image-ids', ami).get('Images', [])
        require(len(images) == 1, f'{ami} is not visible in {self.region}')
        described = images[0]
        require(described.get('State') == 'available', f'{ami} is {described.get("State")}, not available')
        require(described.get('OwnerId') == account, f'{ami} is not owned by account {account}')
        managed = self.aws('kms', 'describe-key', '--key-id', 'alias/aws/ebs')['KeyMetadata']['Arn']
        volumes = [item['Ebs'] for item in described.get('BlockDeviceMappings', []) if 'Ebs' in item]
        require(volumes, f'{ami} has no EBS volumes')
        for volume in volumes:
            require(volume.get('Encrypted') is True, f'{ami} has an unencrypted snapshot {volume.get("SnapshotId")}')
            snapshot = self.aws('ec2', 'describe-snapshots', '--snapshot-ids', volume['SnapshotId'])['Snapshots'][0]
            require(snapshot.get('KmsKeyId') == managed,
                    f'Snapshot {volume["SnapshotId"]} uses {snapshot.get("KmsKeyId")}, not alias/aws/ebs')
        return described

    def run(self, latest=False, timeout_minutes=90):
        arn = self.pipeline_arn()
        build = self.latest(arn) if latest else self.start(arn)
        ami = self.ami_id(self.wait(build, timeout_minutes))
        described = self.verify(ami)
        print(f'\nami {ami} ({described.get("Name")})', file=self.out)
        print('Pin it in deployment/prod.json:', file=self.out)
        print(json.dumps({'bastion_ami_id': ami}, indent=2), file=self.out)
        return ami


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--region', default='ap-northeast-2')
    parser.add_argument('--pipeline', default=PIPELINE)
    parser.add_argument('--latest', action='store_true', help='Use the newest AVAILABLE image instead of baking')
    parser.add_argument('--timeout-minutes', type=int, default=90)
    args = parser.parse_args(argv)
    try:
        Bake(args.region, args.pipeline).run(latest=args.latest, timeout_minutes=args.timeout_minutes)
    except BakeError as exc:
        print(f'Bake failed: {exc}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
