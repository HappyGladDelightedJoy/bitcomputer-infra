#!/usr/bin/env python3
"""Build and upload the Bastion tool bundle from pinned, verified upstreams.

The Bastion has no internet route, so ``dnf`` and ``curl`` fail there silently.
Every tool it runs arrives as one archive placed in the tools bucket and read
back through the S3 gateway endpoint. This builds that archive the same way
every time: fixed versions, a checksum verified against
``deployment/bastion-tools.json`` before anything is unpacked, and a
reproducible tar so an unchanged manifest yields an unchanged bundle sha256.

The layout is dictated by the SSM document in
``modules/40-platform/50-bastion-tools.tf``: kubectl, helm and eksctl sit at the
archive root, and the AWS CLI keeps its own ``aws/`` directory with ``install``.

Run this on Linux (the CI runner, or WSL). Unpacking the AWS CLI needs ``unzip``
because that archive carries symlinks and executable bits that a naive
extraction would flatten into broken regular files.
"""
import argparse
import gzip
import hashlib
import io
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import urllib.error
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = 'deployment/bastion-tools.json'
KEY_PREFIX = 'bastion/'
MAX_BYTES = 200 * 1024 * 1024
LAYOUTS = ('file', 'tar', 'zip')
# The SSM document installs exactly these; a bundle missing one fails on the host.
REQUIRED = ('kubectl', 'helm', 'eksctl', 'aws/install')


class ToolsError(ValueError):
    pass


def require(condition, message):
    if not condition:
        raise ToolsError(message)


def download(url):
    require(url.startswith('https://'), f'Refusing a non-HTTPS source: {url}')
    try:
        with urllib.request.urlopen(url, timeout=120) as response:
            payload = response.read(MAX_BYTES + 1)
    except (urllib.error.URLError, OSError) as exc:
        raise ToolsError(f'Download failed for {url}: {exc}') from None
    require(len(payload) <= MAX_BYTES, f'Download exceeds {MAX_BYTES} bytes: {url}')
    return payload


def run_command(argv):
    try:
        subprocess.run(argv, check=True, capture_output=True, text=True, encoding='utf-8')
    except subprocess.CalledProcessError as exc:
        raise ToolsError(f'{Path(argv[0]).name} failed with exit {exc.returncode}') from None
    except OSError as exc:
        raise ToolsError(f'{Path(argv[0]).name} could not be started: {exc}') from None
    return ''


class Bundle:
    def __init__(self, root=ROOT, fetch=download, command=run_command, out=sys.stdout):
        self.root = Path(root).resolve()
        self.fetch = fetch
        self.command = command
        self.out = out

    def manifest(self):
        path = self.root / MANIFEST
        require(path.is_file(), f'{MANIFEST} is missing')
        try:
            document = json.loads(path.read_text(encoding='utf-8'))
        except (ValueError, OSError) as exc:
            raise ToolsError(f'{MANIFEST} is not valid JSON') from exc
        tools = document.get('tools')
        require(isinstance(tools, dict) and tools, f'{MANIFEST} declares no tools')
        for name, entry in tools.items():
            for key in ('version', 'url', 'sha256', 'layout', 'path'):
                require(bool(entry.get(key)), f'{name} is missing {key}')
            require(entry['layout'] in LAYOUTS, f'{name} has an unknown layout: {entry["layout"]}')
            require(re.fullmatch(r'[a-f0-9]{64}', entry['sha256']) is not None,
                    f'{name} has no pinned sha256; copy the published checksum into the manifest')
            require(re.fullmatch(r'[a-z0-9][a-z0-9._/-]*', entry['path']) is not None,
                    f'{name} has an unsafe path')
            if entry['layout'] == 'tar':
                require(bool(entry.get('member')), f'{name} must name the member to extract')
        return tools

    def verified(self, name, entry):
        payload = self.fetch(entry['url'])
        actual = hashlib.sha256(payload).hexdigest()
        require(actual == entry['sha256'],
                f'{name} checksum mismatch: manifest {entry["sha256"]}, downloaded {actual}')
        print(f'ok  {name} {entry["version"]} verified', file=self.out)
        return payload

    def stage(self, staging, tools):
        for name, entry in sorted(tools.items()):
            payload = self.verified(name, entry)
            target = staging / entry['path']
            target.parent.mkdir(parents=True, exist_ok=True)
            if entry['layout'] == 'file':
                target.write_bytes(payload)
                target.chmod(0o755)
            elif entry['layout'] == 'tar':
                with tarfile.open(fileobj=io.BytesIO(payload), mode='r:gz') as archive:
                    member = archive.extractfile(entry['member'])
                    require(member is not None, f'{name} archive has no member {entry["member"]}')
                    target.write_bytes(member.read())
                target.chmod(0o755)
            else:
                # unzip, not zipfile: the AWS CLI archive carries symlinks and
                # executable bits that Python's extractor turns into plain files.
                archive = staging.parent / f'{name}.zip'
                archive.write_bytes(payload)
                self.command(['unzip', '-q', '-o', str(archive), '-d', str(staging)])
                archive.unlink()
        missing = [entry for entry in REQUIRED if not (staging / entry).exists()]
        require(not missing, 'Bundle is missing what the SSM document installs: ' + ', '.join(missing))

    def pack(self, staging, destination):
        """A reproducible archive: sorted names, no owners, no timestamps.

        An unchanged manifest must produce an unchanged sha256, otherwise every
        rebuild rewrites deployment/prod.json and reinstalls on the Bastion for
        no reason.
        """
        def reset(info):
            info.uid = info.gid = 0
            info.uname = info.gname = ''
            info.mtime = 0
            return info

        entries = sorted(path for path in staging.rglob('*'))
        with open(destination, 'wb') as raw:
            with gzip.GzipFile(fileobj=raw, mode='wb', mtime=0) as compressed:
                with tarfile.open(fileobj=compressed, mode='w', format=tarfile.GNU_FORMAT) as archive:
                    for path in entries:
                        archive.add(path, arcname=str(path.relative_to(staging)).replace(os.sep, '/'),
                                    recursive=False, filter=reset)
        return hashlib.sha256(destination.read_bytes()).hexdigest()

    def bucket(self, environment):
        identity = json.loads(self.capture(['aws', 'sts', 'get-caller-identity', '--output', 'json']) or '{}')
        account = identity.get('Account', '')
        require(re.fullmatch(r'\d{12}', account) is not None, 'Could not read the AWS account id')
        path = self.root / 'deployment' / f'{environment}.json'
        require(path.is_file(), f'Environment configuration is missing: {environment}.json')
        config = json.loads(path.read_text(encoding='utf-8'))
        prefix = f"{config.get('project_name', 'emr-platform')}-{environment}"
        return f'{prefix}-tools-{account}'

    def capture(self, argv):
        try:
            result = subprocess.run(argv, check=True, capture_output=True, text=True, encoding='utf-8')
        except subprocess.CalledProcessError as exc:
            raise ToolsError(f'{Path(argv[0]).name} failed with exit {exc.returncode}') from None
        except OSError as exc:
            raise ToolsError(f'{Path(argv[0]).name} could not be started: {exc}') from None
        return result.stdout

    def upload(self, environment, path, key, region):
        bucket = self.bucket(environment)
        self.command(['aws', 's3api', 'put-object', '--region', region, '--bucket', bucket,
                      '--key', key, '--body', str(path), '--server-side-encryption', 'AES256',
                      '--output', 'json'])
        return bucket

    def run(self, environment='prod', out_dir='build/bastion-tools', upload=False, region='ap-northeast-2'):
        tools = self.manifest()
        destination = self.root / out_dir
        destination.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory() as folder:
            staging = Path(folder) / 'bundle'
            staging.mkdir()
            self.stage(staging, tools)
            built = destination / 'tools.tar.gz'
            checksum = self.pack(staging, built)
        # Content addressing: a new bundle never overwrites the one an older
        # environment still installs, and re-running with the same manifest is a no-op.
        key = f'{KEY_PREFIX}tools-{checksum[:12]}.tar.gz'
        final = destination / Path(key).name
        shutil.move(str(built), final)
        print(f'\nbundle {final.name}\nsha256 {checksum}', file=self.out)
        if upload:
            bucket = self.upload(environment, final, key, region)
            print(f'uploaded s3://{bucket}/{key}', file=self.out)
        block = json.dumps({'bastion_tools_bundle': {'key': key, 'sha256': checksum}}, indent=2)
        print('\nPut this in deployment/%s.json and environments/%s/terraform.tfvars, then apply:\n%s'
              % (environment, environment, block), file=self.out)
        summary = os.environ.get('GITHUB_STEP_SUMMARY')
        if summary:
            with open(summary, 'a', encoding='utf-8') as stream:
                stream.write(f'### Bastion tool bundle\n\n```json\n{block}\n```\n')
        return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description='Build the pinned Bastion tool bundle')
    parser.add_argument('--environment', default='prod', choices=('dev', 'prod'))
    parser.add_argument('--out', default='build/bastion-tools')
    parser.add_argument('--region', default='ap-northeast-2')
    parser.add_argument('--upload', action='store_true', help='Upload to the environment tools bucket')
    args = parser.parse_args(argv)
    try:
        return Bundle().run(args.environment, args.out, args.upload, args.region)
    except ToolsError as exc:
        print(f'::error::{exc}', file=sys.stderr)
        return 2


if __name__ == '__main__':
    sys.exit(main())
