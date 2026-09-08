"""Offline checks for the Bastion tool bundle builder and its workflow wiring."""
import hashlib
import io
import json
from pathlib import Path
import sys
import tarfile
import tempfile
import unittest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import bastion_tools  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]


def tarball(member, payload):
    raw = io.BytesIO()
    with tarfile.open(fileobj=raw, mode='w:gz') as archive:
        info = tarfile.TarInfo(member)
        info.size = len(payload)
        archive.addfile(info, io.BytesIO(payload))
    return raw.getvalue()


BODIES = {
    'kubectl': b'#!/bin/sh\nkubectl\n',
    'helm': tarball('linux-amd64/helm', b'#!/bin/sh\nhelm\n'),
    'eksctl': tarball('eksctl', b'#!/bin/sh\neksctl\n'),
    'awscli': b'PK\x03\x04 pretend zip',
}


def digest(payload):
    return hashlib.sha256(payload).hexdigest()


def manifest(**changes):
    tools = {
        'kubectl': {'version': 'v1.34.11', 'url': 'https://dl.k8s.io/kubectl',
                    'sha256': digest(BODIES['kubectl']), 'layout': 'file', 'path': 'kubectl'},
        'helm': {'version': 'v3.19.0', 'url': 'https://get.helm.sh/helm.tar.gz',
                 'sha256': digest(BODIES['helm']), 'layout': 'tar',
                 'member': 'linux-amd64/helm', 'path': 'helm'},
        'eksctl': {'version': 'v0.230.0', 'url': 'https://github.com/eksctl.tar.gz',
                   'sha256': digest(BODIES['eksctl']), 'layout': 'tar',
                   'member': 'eksctl', 'path': 'eksctl'},
        'awscli': {'version': '2.31.29', 'url': 'https://awscli.amazonaws.com/awscli.zip',
                   'sha256': digest(BODIES['awscli']), 'layout': 'zip', 'path': 'aws'},
    }
    for name, patch in changes.items():
        tools[name] = {**tools[name], **patch} if patch else tools.pop(name, None)
    return {'tools': {name: entry for name, entry in tools.items() if entry}}


class FakeCommand:
    """Stands in for unzip and the AWS CLI, and records every invocation."""

    def __init__(self, produce=('aws/install',)):
        self.calls = []
        self.produce = produce

    def __call__(self, argv):
        self.calls.append(argv)
        if Path(argv[0]).name == 'unzip':
            target = Path(argv[argv.index('-d') + 1])
            for relative in self.produce:
                path = target / relative
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(b'#!/bin/sh\naws installer\n')
                path.chmod(0o755)
        return ''


class Harness:
    """A throwaway repository root holding only what the builder reads."""

    def __init__(self, document=None):
        self.folder = tempfile.TemporaryDirectory()
        self.root = Path(self.folder.name)
        (self.root / 'deployment').mkdir()
        (self.root / 'deployment/bastion-tools.json').write_text(
            json.dumps(document if document is not None else manifest()), encoding='utf-8')
        (self.root / 'deployment/prod.json').write_text(
            json.dumps({'environment': 'prod', 'region': 'ap-northeast-2',
                        'cluster_name': 'emr-platform-prod'}), encoding='utf-8')

    def bundle(self, command=None, bodies=None):
        bodies = BODIES if bodies is None else bodies
        urls = {entry['url']: bodies[name]
                for name, entry in json.loads(
                    (self.root / 'deployment/bastion-tools.json').read_text(encoding='utf-8'))['tools'].items()
                if name in bodies}
        return bastion_tools.Bundle(root=self.root, fetch=lambda url: urls[url],
                                    command=command or FakeCommand(), out=io.StringIO())

    def close(self):
        self.folder.cleanup()


class ManifestTests(unittest.TestCase):
    def build(self, document):
        harness = Harness(document)
        self.addCleanup(harness.close)
        return harness.bundle()

    def test_a_missing_checksum_is_rejected(self):
        bundle = self.build(manifest(kubectl={'sha256': ''}))
        with self.assertRaises(bastion_tools.ToolsError) as caught:
            bundle.manifest()
        self.assertIn('missing sha256', str(caught.exception))

    def test_a_placeholder_checksum_is_rejected(self):
        bundle = self.build(manifest(kubectl={'sha256': 'TODO'}))
        with self.assertRaises(bastion_tools.ToolsError) as caught:
            bundle.manifest()
        self.assertIn('pinned sha256', str(caught.exception))

    def test_an_unknown_layout_is_rejected(self):
        bundle = self.build(manifest(helm={'layout': 'msi'}))
        with self.assertRaises(bastion_tools.ToolsError):
            bundle.manifest()

    def test_a_path_escaping_the_bundle_is_rejected(self):
        bundle = self.build(manifest(kubectl={'path': '../kubectl'}))
        with self.assertRaises(bastion_tools.ToolsError):
            bundle.manifest()

    def test_a_tar_entry_without_a_member_is_rejected(self):
        entry = dict(manifest()['tools']['helm'])
        entry.pop('member')
        document = manifest()
        document['tools']['helm'] = entry
        with self.assertRaises(bastion_tools.ToolsError):
            self.build(document).manifest()


class BuildTests(unittest.TestCase):
    def setUp(self):
        self.harness = Harness()
        self.addCleanup(self.harness.close)

    def test_a_bundle_is_built_and_content_addressed(self):
        bundle = self.harness.bundle()
        self.assertEqual(bundle.run(out_dir='build/one'), 0)
        built = list((self.harness.root / 'build/one').glob('tools-*.tar.gz'))
        self.assertEqual(len(built), 1)
        checksum = hashlib.sha256(built[0].read_bytes()).hexdigest()
        self.assertEqual(built[0].name, f'tools-{checksum[:12]}.tar.gz')

    def test_the_same_manifest_produces_the_same_bundle(self):
        # A rebuild that changes the checksum would rewrite prod.json and
        # reinstall on the Bastion for no reason.
        first = self.harness.bundle()
        first.run(out_dir='build/first')
        second = self.harness.bundle()
        second.run(out_dir='build/second')
        names = [next((self.harness.root / f'build/{which}').glob('tools-*.tar.gz')).name
                 for which in ('first', 'second')]
        self.assertEqual(names[0], names[1])

    def test_the_archive_holds_what_the_ssm_document_installs(self):
        bundle = self.harness.bundle()
        bundle.run(out_dir='build/layout')
        built = next((self.harness.root / 'build/layout').glob('tools-*.tar.gz'))
        with tarfile.open(built) as archive:
            names = set(archive.getnames())
        for required in bastion_tools.REQUIRED:
            self.assertIn(required, names)

    def test_a_checksum_mismatch_stops_the_build(self):
        bodies = dict(BODIES, kubectl=b'a different binary')
        bundle = self.harness.bundle(bodies=bodies)
        with self.assertRaises(bastion_tools.ToolsError) as caught:
            bundle.run(out_dir='build/mismatch')
        self.assertIn('checksum mismatch', str(caught.exception))

    def test_a_bundle_missing_the_aws_installer_is_refused(self):
        bundle = self.harness.bundle(command=FakeCommand(produce=('aws/README',)))
        with self.assertRaises(bastion_tools.ToolsError) as caught:
            bundle.run(out_dir='build/incomplete')
        self.assertIn('aws/install', str(caught.exception))

    def test_nothing_is_uploaded_unless_asked(self):
        command = FakeCommand()
        self.harness.bundle(command=command).run(out_dir='build/local')
        self.assertEqual([Path(call[0]).name for call in command.calls], ['unzip'])


class WorkflowTests(unittest.TestCase):
    def workflow(self):
        return yaml.load((ROOT / '.github/workflows/infra.yml').read_text(encoding='utf-8'),
                         Loader=yaml.BaseLoader)

    def test_bundle_tools_is_a_dispatch_operation(self):
        options = self.workflow()['on']['workflow_dispatch']['inputs']['operation']['options']
        self.assertIn('bundle-tools', options)

    def test_the_bundle_job_uploads_but_never_applies(self):
        job = self.workflow()['jobs']['bundle']
        body = yaml.dump(job)
        self.assertIn('bastion_tools.py', body)
        self.assertNotIn('terraform', body)

    def test_bundle_tools_does_not_reach_deploy_or_approval(self):
        for name in ('deploy', 'approval'):
            self.assertNotIn('bundle-tools', self.workflow()['jobs'][name]['if'])


class RepositoryManifestTests(unittest.TestCase):
    """The committed manifest must stay usable without touching the network."""

    def test_the_committed_manifest_validates(self):
        tools = bastion_tools.Bundle(root=ROOT, out=io.StringIO()).manifest()
        self.assertEqual(set(tools), {'kubectl', 'helm', 'eksctl', 'awscli'})
        for name, entry in tools.items():
            self.assertTrue(entry['url'].startswith('https://'), name)
            self.assertIn(entry['version'].lstrip('v'), entry['url'], name)


if __name__ == '__main__':
    unittest.main()
