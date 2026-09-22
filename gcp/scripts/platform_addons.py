#!/usr/bin/env python3
"""Generate ESO values using only the project's mirrored image."""
import argparse
import json
import re
import sys

from common import ConfigError, read_json, require, sanitize_handoff, write_json


def eso_values(outputs, release):
    infra = sanitize_handoff(outputs['handoff']['value'])
    info = outputs['service_handoff']['value']
    require(info['workload_identity_enabled'], 'Workload Identity 연결 apply가 필요합니다')
    addon = release['externalSecrets']
    require(addon['version'] == '2.10.0', '검증한 ESO 차트 2.10.0을 사용하세요. 업그레이드 시 렌더 테스트도 갱신하세요')
    image = addon['image']
    require(re.fullmatch(re.escape(infra['artifact_registry']['mirror']) + r'/external-secrets@sha256:[0-9a-f]{64}', image) is not None, 'ESO 미러 이미지 digest가 필요합니다')
    repository, digest = image.split('@')
    definition = {'repository': repository, 'tag': f"v{addon['version']}@{digest}", 'flavour': ''}
    namespace, account = info['eso_ksa'].split('/')
    return {'fullnameOverride': 'external-secrets', 'installCRDs': True,
            'image': definition,
            'serviceAccount': {'name': account, 'create': True,
                               'annotations': {'iam.gke.io/gcp-service-account': infra['secrets']['eso_service_account']}},
            'webhook': {'image': definition}, 'certController': {'image': definition}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--terraform-output', required=True)
    parser.add_argument('--release', required=True)
    parser.add_argument('--output', required=True)
    args = parser.parse_args()
    try:
        write_json(args.output, eso_values(read_json(args.terraform_output), read_json(args.release)))
        print('ESO values 생성 완료. 이미지와 차트는 Artifact Registry에 미리 게시해야 합니다.')
        return 0
    except (ConfigError, OSError, KeyError, ValueError) as exc:
        print(f'중단: {exc}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
