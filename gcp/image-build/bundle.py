#!/usr/bin/env python3
"""Verify a reviewed offline bundle, install it, and validate the resulting image."""
import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import platform
import re
import shutil
import stat
import subprocess
import sys
import zipfile


TOOLS = {
    'gcloud': 'google-cloud-sdk/bin/gcloud',
    'gke-gcloud-auth-plugin': 'google-cloud-sdk/bin/gke-gcloud-auth-plugin',
    'kubectl': 'kubectl',
    'helm': 'helm',
}
PACKAGES = {'nfs-common', 'rsync', 'google-guest-agent', 'google-compute-engine-oslogin', 'ca-certificates'}
DESTINATION = Path('/opt/bastion-tools')
PYTHON_SITE_PACKAGES = Path('/usr/local/lib/python3.11/dist-packages')


def safe_relative_path(name):
    path = PurePosixPath(name)
    if (not name or path.is_absolute() or '..' in path.parts or
            str(path) != name or '\\' in name or ':' in name):
        raise ValueError(f'unsafe bundle path: {name}')
    return path


def validate_manifest(manifest):
    if manifest.get('schema_version') != 1 or manifest.get('platform') != 'linux-amd64':
        raise ValueError('schema_version=1 and platform=linux-amd64 are required')
    if not re.fullmatch(r'projects/[a-z][a-z0-9-]+/global/images/[a-z][a-z0-9-]+',
                        manifest.get('source_image', '')):
        raise ValueError('source_image must be an exact projects/PROJECT/global/images/NAME path')
    versions = manifest.get('versions', {})
    if set(versions) != set(TOOLS) | {'python', 'pyyaml'}:
        raise ValueError('all six runtime versions are required')
    for name, version in versions.items():
        pattern = (r'\d+\.\d+\.\d+(?:[-+][A-Za-z0-9.-]+)?'
                   if name == 'gke-gcloud-auth-plugin' else r'v?\d+\.\d+\.\d+')
        if not isinstance(version, str) or not re.fullmatch(pattern, version):
            raise ValueError(f'{name}: an exact release version is required')
    if tuple(map(int, versions['python'].split('.'))) < (3, 11, 0):
        raise ValueError('Python 3.11+ is required')
    if versions['pyyaml'] != '6.0.3' or not versions['helm'].startswith('v3.'):
        raise ValueError('PyYAML 6.0.3 and Helm 3 are required')
    packages = manifest.get('os_packages', {})
    if set(packages) != PACKAGES or not all(isinstance(v, str) and re.fullmatch(r'[0-9][A-Za-z0-9.+:~_-]*', v) for v in packages.values()):
        raise ValueError('exact reviewed OS package versions are required')
    files = manifest.get('files', {})
    if not isinstance(files, dict) or not set(TOOLS.values()).issubset(files):
        raise ValueError('bundle must include gcloud, auth plugin, kubectl and helm')
    for name, digest in files.items():
        safe_relative_path(name)
        if not isinstance(digest, str) or not re.fullmatch(r'[0-9a-f]{64}', digest):
            raise ValueError(f'{name}: lowercase SHA256 required; placeholders are not accepted')
    offline = manifest.get('offline_packages', {})
    if set(offline) != {'pyyaml_wheel', 'debs'}:
        raise ValueError('offline PyYAML wheel and Debian packages are required')
    wheel = offline['pyyaml_wheel']
    debs = offline['debs']
    if (not isinstance(wheel, str) or not wheel.endswith('.whl') or
            not safe_relative_path(wheel).parts[0:2] == ('offline', 'python')):
        raise ValueError('pyyaml_wheel must be a reviewed wheel under offline/python')
    if (not isinstance(debs, list) or not debs or len(debs) != len(set(debs)) or
            not all(isinstance(name, str) and name.endswith('.deb') and
                    safe_relative_path(name).parts[0:2] == ('offline', 'deb') for name in debs)):
        raise ValueError('debs must be unique reviewed packages under offline/deb')
    required_debs = {'nfs-common', 'libevent-core-2.1-7', 'rsync'}
    missing_debs = {
        package for package in required_debs
        if not any(PurePosixPath(name).name.startswith(f'{package}_') for name in debs)
    }
    if missing_debs:
        raise ValueError(f'offline packages are missing required debs: {sorted(missing_debs)}')
    if wheel not in files or not set(debs).issubset(files):
        raise ValueError('every offline package must be present in the hashed file inventory')


def verify_bundle(root, manifest):
    validate_manifest(manifest)
    root = Path(root)
    if not root.is_dir() or root.is_symlink():
        raise ValueError('bundle must be a real directory')
    actual = set()
    for path in root.rglob('*'):
        if path.is_symlink() or not (path.is_file() or path.is_dir()):
            raise ValueError(f'links and special files are forbidden: {path}')
        if path.is_file():
            actual.add(path.relative_to(root).as_posix())
    if actual != set(manifest['files']):
        raise ValueError('bundle inventory differs from manifest (missing or extra files)')
    for name, expected in manifest['files'].items():
        with (root / name).open('rb') as stream:
            digest = hashlib.file_digest(stream, 'sha256').hexdigest()
        if digest != expected:
            raise ValueError(f'SHA256 mismatch: {name}')


def run(command):
    env = dict(os.environ, PATH='/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin',
               CLOUDSDK_CORE_DISABLE_FILE_LOGGING='true', CLOUDSDK_CORE_DISABLE_USAGE_REPORTING='true',
               CLOUDSDK_COMPONENT_MANAGER_DISABLE_UPDATE_CHECK='true')
    return subprocess.check_output(command, text=True, stderr=subprocess.STDOUT, env=env).strip()


def run_checked(command):
    env = dict(os.environ, PATH='/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin',
               DEBIAN_FRONTEND='noninteractive')
    subprocess.check_call(command, env=env)


def install_pyyaml_wheel(wheel, destination=PYTHON_SITE_PACKAGES):
    destination = Path(destination)
    if (destination / 'yaml').exists() or (destination / 'pyyaml-6.0.3.dist-info').exists():
        raise ValueError('PyYAML destination already exists; use a clean reviewed base image')
    with zipfile.ZipFile(wheel) as archive:
        members = archive.infolist()
        names = {member.filename for member in members}
        if (not any(name.startswith('yaml/') for name in names) or
                not any(name.startswith('pyyaml-6.0.3.dist-info/') for name in names)):
            raise ValueError('wheel is not the reviewed PyYAML 6.0.3 layout')
        for member in members:
            path = safe_relative_path(member.filename.rstrip('/'))
            mode = member.external_attr >> 16
            if stat.S_ISLNK(mode):
                raise ValueError(f'wheel links are forbidden: {member.filename}')
            target = destination.joinpath(*path.parts)
            if member.is_dir():
                target.mkdir(parents=True, exist_ok=True)
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            if target.exists():
                raise ValueError(f'wheel destination already exists: {member.filename}')
            with archive.open(member) as source, target.open('xb') as output:
                shutil.copyfileobj(source, output)


def install_offline_packages(root, manifest, site_packages=PYTHON_SITE_PACKAGES,
                             runner=run_checked):
    root = Path(root)
    offline = manifest['offline_packages']
    runner(['dpkg', '--install', *[str(root / name) for name in offline['debs']]])
    install_pyyaml_wheel(root / offline['pyyaml_wheel'], site_packages)


def validate_system(manifest, runner=run):
    validate_manifest(manifest)
    expected = manifest['versions']
    observed = {
        'python': runner(['python3', '--version']).removeprefix('Python ').strip(),
        'pyyaml': runner(['python3', '-c', 'import yaml; print(yaml.__version__)']).strip(),
        'gcloud': json.loads(runner(['gcloud', 'version', '--format=json']))['Google Cloud SDK'],
        'gke-gcloud-auth-plugin': runner(['gke-gcloud-auth-plugin', '--version']).strip().removeprefix('Kubernetes v'),
        'kubectl': json.loads(runner(['kubectl', 'version', '--client=true', '-o', 'json']))['clientVersion']['gitVersion'],
        'helm': runner(['helm', 'version', '--template', '{{.Version}}']).strip(),
    }
    for name, version in expected.items():
        if observed[name] != version:
            raise ValueError(f'{name}: expected {version}, found {observed[name]}')
    for package, version in manifest['os_packages'].items():
        actual = runner(['dpkg-query', '-W', '-f=${Status}|${Version}', package])
        if actual != 'install ok installed|' + version:
            raise ValueError(f'{package}: expected installed {version}, found {actual}')
    runner(['mount.nfs', '-V'])
    runner(['rsync', '--version'])


def install_bundle(root, manifest):
    verify_bundle(root, manifest)
    if platform.system() != 'Linux' or platform.machine() not in {'x86_64', 'amd64'} or os.geteuid() != 0:
        raise ValueError('installation requires Linux amd64 root on a disposable build VM')
    if DESTINATION.exists():
        raise ValueError(f'{DESTINATION} already exists; use a clean reviewed base image')
    install_offline_packages(root, manifest)
    shutil.copytree(root, DESTINATION)
    for path in DESTINATION.rglob('*'):
        path.chmod(0o755 if path.is_dir() else 0o644)
    for name, relative in TOOLS.items():
        target = DESTINATION / relative
        target.chmod(0o755)
        link = Path('/usr/local/bin') / name
        if link.exists() or link.is_symlink():
            raise ValueError(f'{link} already exists; use a clean reviewed base image')
        if name == 'gcloud':
            # Use the reviewed system Python, never an unverified SDK interpreter.
            link.write_text('#!/bin/sh\nexport CLOUDSDK_PYTHON=/usr/bin/python3\nexec /opt/bastion-tools/google-cloud-sdk/bin/gcloud "$@"\n')
            link.chmod(0o755)
        else:
            link.symlink_to(target)
    validate_system(manifest)
    record = Path('/usr/local/share/bastion-image')
    record.mkdir(parents=True, exist_ok=True)
    (record / 'manifest.json').write_text(json.dumps(manifest, indent=2) + '\n')
    shutil.copy2(__file__, record / 'bundle.py')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['verify', 'install', 'check-system'])
    parser.add_argument('--manifest', required=True, type=Path)
    parser.add_argument('--bundle', type=Path)
    parser.add_argument('--source-image', help='must match Packer source_image exactly')
    args = parser.parse_args()
    manifest = json.loads(args.manifest.read_text(encoding='utf-8'))
    validate_manifest(manifest)
    if args.source_image and args.source_image != manifest['source_image']:
        raise ValueError('Packer source image differs from reviewed manifest')
    if args.action == 'check-system':
        validate_system(manifest)
    else:
        if args.bundle is None:
            parser.error('--bundle is required for verify/install')
        (install_bundle if args.action == 'install' else verify_bundle)(args.bundle, manifest)
    print(f'{args.action}: verified')


if __name__ == '__main__':
    try:
        main()
    except (ValueError, OSError, KeyError, subprocess.CalledProcessError) as exc:
        print(f'ERROR: {exc}', file=sys.stderr)
        sys.exit(1)
