"""Offline checks for the Bastion AMI bake script and the bootstrap recipe it drives."""
import io
import json
from pathlib import Path
import re
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import bake_bastion_ami  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
REGION = 'ap-northeast-2'
ACCOUNT = '987622176301'
PIPELINE_ARN = f'arn:aws:imagebuilder:{REGION}:{ACCOUNT}:image-pipeline/emr-platform-bastion'
BUILD_ARN = f'arn:aws:imagebuilder:{REGION}:{ACCOUNT}:image/emr-platform-bastion-dc816b965d9b/1.0.0/1'
MANAGED_KEY = f'arn:aws:kms:{REGION}:{ACCOUNT}:key/11111111-2222-3333-4444-555555555555'
AMI = 'ami-0123456789abcdef0'


def image(status, reason=None):
    state = {'status': status}
    if reason:
        state['reason'] = reason
    body = {'state': state}
    if status == 'AVAILABLE':
        body['outputResources'] = {'amis': [{'region': REGION, 'image': AMI}]}
    return {'image': body}


class FakeAws:
    def __init__(self, statuses=('BUILDING', 'TESTING', 'AVAILABLE'), overrides=None):
        self.calls = []
        self.statuses = list(statuses)
        self.overrides = dict(overrides or {})

    def canned(self, service, operation):
        return {
            ('imagebuilder', 'list-image-pipelines'): {
                'imagePipelineList': [{'name': 'emr-platform-bastion', 'arn': PIPELINE_ARN}]},
            ('imagebuilder', 'start-image-pipeline-execution'): {'imageBuildVersionArn': BUILD_ARN},
            ('imagebuilder', 'list-image-pipeline-images'): {'imageSummaryList': [
                {'arn': BUILD_ARN.replace('/1', '/0'), 'dateCreated': '2026-08-01T00:00:00Z',
                 'state': {'status': 'AVAILABLE'}},
                {'arn': BUILD_ARN, 'dateCreated': '2026-09-01T00:00:00Z', 'state': {'status': 'AVAILABLE'}},
                {'arn': BUILD_ARN.replace('/1', '/2'), 'dateCreated': '2026-09-13T00:00:00Z',
                 'state': {'status': 'FAILED'}},
            ]},
            ('sts', 'get-caller-identity'): {'Account': ACCOUNT},
            ('ec2', 'describe-images'): {'Images': [{
                'ImageId': AMI, 'Name': 'emr-platform-bastion-2026-09-13T00-00-00Z', 'State': 'available',
                'OwnerId': ACCOUNT,
                'BlockDeviceMappings': [{'DeviceName': '/dev/xvda',
                                         'Ebs': {'Encrypted': True, 'SnapshotId': 'snap-0abc'}}]}]},
            ('ec2', 'describe-snapshots'): {'Snapshots': [{'SnapshotId': 'snap-0abc', 'KmsKeyId': MANAGED_KEY}]},
            ('kms', 'describe-key'): {'KeyMetadata': {'Arn': MANAGED_KEY}},
        }.get((service, operation), {})

    def __call__(self, argv):
        self.calls.append(argv)
        service, operation = argv[1], argv[2]
        if (service, operation) in self.overrides:
            return json.dumps(self.overrides[(service, operation)])
        if (service, operation) == ('imagebuilder', 'get-image'):
            status = self.statuses.pop(0) if len(self.statuses) > 1 else self.statuses[0]
            return json.dumps(image(status, 'component step failed' if status == 'FAILED' else None))
        return json.dumps(self.canned(service, operation))

    def operations(self):
        return [tuple(argv[1:3]) for argv in self.calls]


class Clock:
    def __init__(self):
        self.value = 0.0

    def now(self):
        return self.value

    def sleep(self, seconds):
        self.value += seconds


def bake(fake, clock=None):
    clock = clock or Clock()
    return bake_bastion_ami.Bake(REGION, command=fake, sleep=clock.sleep, now=clock.now, out=io.StringIO())


class BakeTests(unittest.TestCase):
    def test_a_build_is_started_waited_on_and_its_ami_printed(self):
        fake = FakeAws()
        runner = bake(fake)
        self.assertEqual(runner.run(), AMI)
        self.assertIn(('imagebuilder', 'start-image-pipeline-execution'), fake.operations())
        self.assertEqual(fake.operations().count(('imagebuilder', 'get-image')), 3)
        self.assertIn('"bastion_ami_id": "ami-0123456789abcdef0"', runner.out.getvalue())

    def test_every_call_is_pinned_to_the_region(self):
        fake = FakeAws()
        bake(fake).run()
        for argv in fake.calls:
            self.assertEqual(argv[argv.index('--region') + 1], REGION)

    def test_latest_uses_the_newest_available_image_without_building(self):
        fake = FakeAws(statuses=('AVAILABLE',))
        bake(fake).run(latest=True)
        self.assertNotIn(('imagebuilder', 'start-image-pipeline-execution'), fake.operations())
        get = next(argv for argv in fake.calls if argv[1:3] == ['imagebuilder', 'get-image'])
        self.assertEqual(get[get.index('--image-build-version-arn') + 1], BUILD_ARN)

    def test_latest_without_an_available_image_is_refused(self):
        fake = FakeAws(overrides={('imagebuilder', 'list-image-pipeline-images'): {'imageSummaryList': []}})
        with self.assertRaises(bake_bastion_ami.BakeError) as caught:
            bake(fake).run(latest=True)
        self.assertIn('no AVAILABLE image', str(caught.exception))

    def test_a_missing_pipeline_points_at_bootstrap(self):
        fake = FakeAws(overrides={('imagebuilder', 'list-image-pipelines'): {'imagePipelineList': []}})
        with self.assertRaises(bake_bastion_ami.BakeError) as caught:
            bake(fake).run()
        self.assertIn('apply 00-bootstrap first', str(caught.exception))

    def test_a_failed_build_reports_its_reason(self):
        fake = FakeAws(statuses=('BUILDING', 'FAILED'))
        with self.assertRaises(bake_bastion_ami.BakeError) as caught:
            bake(fake).run()
        self.assertIn('FAILED: component step failed', str(caught.exception))

    def test_a_slow_build_times_out_without_cancelling_it(self):
        fake = FakeAws(statuses=('BUILDING',))
        with self.assertRaises(bake_bastion_ami.BakeError) as caught:
            bake(fake).run(timeout_minutes=5)
        self.assertIn('rerun with --latest', str(caught.exception))
        self.assertNotIn('cancel-image-creation', [argv[2] for argv in fake.calls])

    def test_a_snapshot_on_a_customer_managed_key_is_refused(self):
        other = MANAGED_KEY.replace('11111111', '99999999')
        fake = FakeAws(overrides={('ec2', 'describe-snapshots'): {
            'Snapshots': [{'SnapshotId': 'snap-0abc', 'KmsKeyId': other}]}})
        with self.assertRaises(bake_bastion_ami.BakeError) as caught:
            bake(fake).run()
        self.assertIn('not alias/aws/ebs', str(caught.exception))

    def test_an_unencrypted_snapshot_is_refused(self):
        described = FakeAws().canned('ec2', 'describe-images')
        described['Images'][0]['BlockDeviceMappings'][0]['Ebs']['Encrypted'] = False
        fake = FakeAws(overrides={('ec2', 'describe-images'): described})
        with self.assertRaises(bake_bastion_ami.BakeError) as caught:
            bake(fake).run()
        self.assertIn('unencrypted snapshot', str(caught.exception))

    def test_an_ami_from_another_account_is_refused(self):
        described = FakeAws().canned('ec2', 'describe-images')
        described['Images'][0]['OwnerId'] = '111111111111'
        fake = FakeAws(overrides={('ec2', 'describe-images'): described})
        with self.assertRaises(bake_bastion_ami.BakeError) as caught:
            bake(fake).run()
        self.assertIn('not owned by account', str(caught.exception))


class RecipeTests(unittest.TestCase):
    """The recipe installs from deployment/bastion-tools.json; the two must not drift."""

    def setUp(self):
        self.recipe = (ROOT / '00-bootstrap' / '70-bastion-image.tf').read_text(encoding='utf-8')
        self.tools = json.loads((ROOT / 'deployment' / 'bastion-tools.json').read_text(encoding='utf-8'))['tools']

    def test_every_pinned_tool_has_an_install_step(self):
        block = re.search(r'bastion_tool_install = \{(.*?)\n  \}\n', self.recipe, re.S).group(1)
        installed = set(re.findall(r'^    ([a-z]+) = \[', block, re.M))
        self.assertEqual(installed, set(self.tools))
        order = re.search(r'for tool in \[([^\]]*)\]', self.recipe).group(1)
        self.assertEqual(set(re.findall(r'"([a-z]+)"', order)), set(self.tools))

    def test_every_download_is_checked_against_the_pinned_digest(self):
        for name in self.tools:
            self.assertIn(f"'${{local.bastion_tools.{name}.sha256}}'", self.recipe)
            self.assertIn(f"'${{local.bastion_tools.{name}.url}}'", self.recipe)
        self.assertEqual(self.recipe.count('sha256sum -c -'), len(self.tools))

    def test_snapshots_use_the_aws_managed_key(self):
        self.assertIn('name = "alias/aws/ebs"', self.recipe)
        self.assertIn('kms_key_id            = data.aws_kms_alias.ebs.target_key_arn', self.recipe)

    def test_build_instances_have_no_inbound_rule(self):
        self.assertNotIn('aws_vpc_security_group_ingress_rule', self.recipe)
        self.assertNotIn('ingress {', self.recipe)


if __name__ == '__main__':
    unittest.main()
