"""Build a pinned release from the two existing GitHub publisher receipts."""
import argparse
import re
import sys

from common import read_json, write_json
from gitops import check_gke_version
from local_contract import require


def build_release(profile, app, platform):
    base = f"{profile['region']}-docker.pkg.dev/{profile['project_id']}/"
    repositories = profile['repository_names']
    image_registry = base + repositories['images']
    mirror = base + repositories['mirror']
    charts = base + repositories['charts']
    require(set(app) == {'frontend', 'spring-boot'}, '동일 실행에서 게시한 앱 이미지 두 개가 필요합니다')
    revision = app['frontend']['source_sha']
    require(re.fullmatch(r'[0-9a-f]{40}', revision), '앱 source SHA 형식 오류')
    for name, record in app.items():
        require(record.get('source_sha') == revision and record.get('result') in ('publish', 'reuse'),
                '서로 다른 앱 실행의 게시 결과가 섞였습니다')
        require(re.fullmatch(re.escape(image_registry + '/' + name) + r'@sha256:[0-9a-f]{64}', record.get('image', '')),
                '앱 registry/digest 불일치')
    images, versions = {}, {}
    for record in platform['images']:
        match = re.fullmatch(re.escape(mirror) + r'/([a-z0-9-]+)@sha256:[0-9a-f]{64}', record['ref'])
        require(match and match[1] not in images, '미러 registry/digest 중복 또는 불일치')
        images[match[1]] = record['ref']
    for record in platform['charts']:
        match = re.fullmatch(re.escape(charts) + r'/([a-z0-9-]+):([0-9]+\.[0-9]+\.[0-9]+)', record['ref'])
        require(match and match[1] not in versions and re.fullmatch(r'sha256:[0-9a-f]{64}', record['digest']),
                '차트 registry/version/digest 중복 또는 불일치')
        versions[match[1]] = match[2]
    require(set(images) == {'argocd', 'argocd-redis', 'external-secrets', 'cloud-sql-proxy'}
            and set(versions) == {'emr-gcp-dr', 'argo-cd', 'external-secrets'}, '필수 플랫폼 게시 결과가 누락됐습니다')
    require(versions['argo-cd'] == '10.9.2' and versions['external-secrets'] == '2.10.0',
            '현재 GitOps bootstrap이 검증한 플랫폼 차트 버전과 다릅니다')
    version = profile['dynamic']['gke_version']
    check_gke_version(version)
    return {'version': versions['emr-gcp-dr'], 'app_revision': revision, 'redis_tls_compatible': True,
            'images': {'frontend': app['frontend']['image'], 'springBoot': app['spring-boot']['image'],
                       'sqlProxy': images['cloud-sql-proxy']}, 'gke_version': version,
            'externalSecrets': {'version': versions['external-secrets'], 'image': images['external-secrets']},
            'argocd': {'chartVersion': versions['argo-cd'], 'version': 'v3.5.3',
                       'image': images['argocd'], 'redisImage': images['argocd-redis']}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for option in ('profile', 'app-receipt', 'platform-receipt', 'out'):
        parser.add_argument('--' + option, required=True)
    parser.add_argument('--confirm-redis-tls', action='store_true')
    args = parser.parse_args()
    try:
        require(args.confirm_redis_tls, '게시 앱의 Redis AUTH/TLS 호환 검사 결과를 확인하세요')
        value = build_release(read_json(args.profile), read_json(args.app_receipt), read_json(args.platform_receipt))
        write_json(args.out, value)
        print('게시 결과로 release 생성 완료. 새 이미지 게시·Git 변경·클러스터 배포 없음')
        return 0
    except (ValueError, KeyError, TypeError, OSError) as exc:
        print(f'중단: {exc}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
