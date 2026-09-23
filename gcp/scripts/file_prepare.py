"""Prepare Filestore directories from the authorized Bastion, never a root Pod."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

from common import read_config, require, sanitize_handoff

DIRECTORIES = ('certificates', 'images')


def run(argv):
    subprocess.run(argv, check=True, timeout=120)


def prepare(config, runner=run):
    info = sanitize_handoff(config['infrastructure'])
    storage = info['filestore']
    require(storage is not None, 'Filestore must exist before directory preparation')
    source = storage['ip_address'] + ':/' + storage['file_share']
    root = tempfile.mkdtemp(prefix='emr-files-init-')
    mounted = False
    try:
        print('[1/4] Mounting Filestore from the authorized Bastion...', flush=True)
        runner(['sudo', '-n', '/sbin/mount.nfs', '-o',
                'rw,vers=3,proto=tcp,nolock,nosuid,nodev', source, root])
        mounted = True
        print('[2/4] Preparing certificates and images (UID/GID 1000)...', flush=True)
        for name in DIRECTORIES:
            target = str(Path(root) / name)
            runner(['sudo', '-n', 'test', '!', '-L', target])
            runner(['sudo', '-n', 'mkdir', '-p', target])
            runner(['sudo', '-n', 'chown', '1000:1000', target])
            runner(['sudo', '-n', 'chmod', '0770', target])
        print('[3/4] Testing application UID/GID 1000 writes...', flush=True)
        for name in DIRECTORIES:
            runner(['sudo', '-n', 'setpriv', '--reuid=1000', '--regid=1000', '--clear-groups',
                    'sh', '-ec', 'f=$(mktemp "$1/.dr-write-check.XXXXXX"); rm -- "$f"',
                    'sh', str(Path(root) / name)])
        print('[4/4] Directory permissions:', flush=True)
        runner(['sudo', '-n', 'stat', '-c', '%u:%g %a %n',
                *[str(Path(root) / name) for name in DIRECTORIES]])
    finally:
        # Never recursively delete a mountpoint, even after failed unmount.
        if mounted:
            runner(['sudo', '-n', 'umount', root])
        os.rmdir(root)
    print('PASS: directories prepared; UID 1000 write checks passed. Existing files were not restored.', flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', required=True)
    parser.add_argument('--execute', action='store_true')
    parser.add_argument('--confirm-project')
    args = parser.parse_args()
    try:
        config = read_config(args.config)
        info = sanitize_handoff(config['infrastructure'])
        require(info['filestore'] is not None, 'Filestore is missing')
        if not args.execute:
            print(json.dumps({'bastion': info['bastion']['name'], 'filestore': info['filestore'],
                              'directories': DIRECTORIES, 'uid': 1000, 'gid': 1000, 'mode': '0770'}))
            return 0
        require(args.confirm_project == info['project_id'], 'Confirm the target project')
        require(os.name == 'posix', 'Execute on the authorized Linux Bastion via IAP')
        prepare(config)
        return 0
    except (ValueError, KeyError, TypeError, OSError, subprocess.SubprocessError) as exc:
        print(f'File preparation failed: {exc}. Do not activate the app.', file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())