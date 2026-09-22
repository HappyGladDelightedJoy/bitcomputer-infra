#!/usr/bin/env python3
"""Copy pinned images on an Internet-connected operator machine before DR."""
import argparse
import json
import re
import shutil
import subprocess
import sys

from common import ConfigError, read_json, require, sanitize_handoff


def copy_plan(infra, manifest):
    infra = sanitize_handoff(infra)
    images = manifest.get('images')
    require(isinstance(images, list) and images, '이미지 목록이 필요합니다')
    commands, targets = [], set()
    for image in images:
        require(image['repository'] in ('images', 'mirror'), '이미지 저장소는 images 또는 mirror입니다')
        require(re.fullmatch(r'[a-z0-9][a-z0-9._-]*(?:/[a-z0-9][a-z0-9._-]*)*', image['name']) is not None, '이미지 이름 오류')
        require(re.fullmatch(r'[A-Za-z0-9_][A-Za-z0-9_.-]{0,127}', image['tag']) is not None
                and image['tag'] != 'latest', '고정 태그가 필요합니다')
        require(re.fullmatch(r'[a-z0-9.-]+(?::[0-9]+)?/[A-Za-z0-9/_.-]+@sha256:[0-9a-f]{64}', image['source']) is not None,
                '원본은 credential 없는 registry/image@sha256 형식이어야 합니다')
        target = f"{infra['artifact_registry'][image['repository']]}/{image['name']}:{image['tag']}"
        require(target not in targets, '중복 대상 태그')
        targets.add(target)
        commands.append(['crane', 'copy', image['source'], target])
    return commands


def run_text(command):
    require(shutil.which(command[0]) is not None, f'{command[0]} 설치가 필요합니다')
    result = subprocess.run(command, capture_output=True, text=True, check=False, timeout=1800)
    require(result.returncode == 0, f'{command[0]} 작업 실패({result.returncode}); Registry 인증·권한을 확인하세요')
    return result.stdout.strip()


def copy_images(infra, manifest, runner=run_text):
    result = []
    for command in copy_plan(infra, manifest):
        runner(command)
        expected = command[2].split('@')[1]
        actual = runner(['crane', 'digest', command[3]])
        require(actual == expected, '복사한 이미지 digest 불일치')
        repository = command[3].rsplit(':', 1)[0]
        result.append(f'{repository}@{actual}')
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--terraform-output', required=True)
    parser.add_argument('--manifest', required=True)
    parser.add_argument('--execute', action='store_true')
    parser.add_argument('--confirm-project')
    args = parser.parse_args()
    try:
        infra = sanitize_handoff(read_json(args.terraform_output)['handoff']['value'])
        manifest = read_json(args.manifest)
        if not args.execute:
            print(json.dumps(copy_plan(infra, manifest), indent=2))
            return 0
        require(args.confirm_project == infra['project_id'], '--confirm-project 불일치')
        print(json.dumps(copy_images(infra, manifest), indent=2))
        return 0
    except (ConfigError, KeyError, TypeError, OSError, subprocess.TimeoutExpired) as exc:
        print(f'중단: {exc}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
