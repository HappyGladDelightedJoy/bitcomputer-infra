"""Explicit local preparation; never promote SQL or change the service DNS record."""
import argparse
from datetime import datetime, timezone
import json
import os
import re
import shutil
import ssl
import subprocess
import sys

from common import read_json
from local_inputs import LocalInputs, ROOT
from local_contract import require


def certificate_change(certificate, zone, records):
    domain = certificate['domain'].rstrip('.').lower()
    zone = zone.rstrip('.').lower()
    require(domain == zone or domain.endswith('.' + zone), '인증서 도메인과 Hosted Zone 불일치')
    auth = certificate['dns_authorization']
    require(len(auth) == 1, '단일 도메인 DNS authorization이 필요합니다')
    record = auth[0]
    name = record['name'].rstrip('.').lower()
    target = record['data'].rstrip('.').lower()
    require(record['type'] == 'CNAME' and name.startswith('_acme-challenge')
            and name.endswith('.' + domain) and target.endswith('.authorize.certificatemanager.goog'),
            '인증용 CNAME만 등록할 수 있습니다')
    desired = {'Name': name + '.', 'Type': 'CNAME', 'TTL': 300,
               'ResourceRecords': [{'Value': target + '.'}]}
    existing = [r for r in records if r['Name'].rstrip('.').lower() == name]
    if existing:
        require(len(existing) == 1 and existing[0].get('Type') == 'CNAME'
                and not existing[0].get('SetIdentifier')
                and [r['Value'].rstrip('.').lower() for r in existing[0].get('ResourceRecords', [])] == [target],
                '기존 인증 레코드가 다릅니다. 자동 덮어쓰지 않습니다')
        return None
    return {'Comment': 'GCP certificate authorization only',
            'Changes': [{'Action': 'CREATE', 'ResourceRecordSet': desired}]}


def certificate_ready(operator, certificate):
    live = operator.cloud('certificate-manager', 'certificates', 'describe', certificate['name'], '--location=global')
    managed = live.get('managed') or {}
    require(managed.get('domains') == [certificate['domain']], '실제 인증서 도메인 불일치')
    return managed.get('state') == 'ACTIVE'


def prepare_certificate(operator, zone_id, aws_profile, execute=False):
    require(re.fullmatch(r'Z[A-Z0-9]+', zone_id or ''), '명시적인 Route 53 Hosted Zone ID가 필요합니다')
    require(aws_profile and not aws_profile.startswith('-'), '인증용 AWS profile이 필요합니다')
    certificate = (operator.outputs().get('certificate_handoff') or {}).get('value')
    require(certificate, 'connection plan/apply로 인증서를 먼저 생성하세요')
    def aws(service, operation, *args):
        output = operator.command(['aws', service, operation, *args, '--profile', aws_profile, '--output', 'json'])
        return json.loads(output) if output.strip() else {}
    identity = aws('sts', 'get-caller-identity')
    require(identity.get('Account') == operator.profile['aws_source']['account_id'], '인증용 AWS 계정 불일치')
    zone = aws('route53', 'get-hosted-zone', '--id', zone_id)['HostedZone']
    require(not zone.get('Config', {}).get('PrivateZone'), '공개 DNS Hosted Zone이 필요합니다')
    records = aws('route53', 'list-resource-record-sets', '--hosted-zone-id', zone_id)['ResourceRecordSets']
    batch = certificate_change(certificate, zone['Name'], records)
    if batch and execute:
        result = aws('route53', 'change-resource-record-sets', '--hosted-zone-id', zone_id,
                     '--change-batch', json.dumps(batch))
        aws('route53', 'wait', 'resource-record-sets-changed', '--id', result['ChangeInfo']['Id'])
    elif batch:
        print(json.dumps({'mode': 'review', 'change': batch}, ensure_ascii=False))
        return
    require(certificate_ready(operator, certificate),
            '인증서가 아직 ACTIVE가 아닙니다. 인증 CNAME은 유지하고 발급 후 같은 명령을 다시 실행하세요')
    print('인증용 DNS와 인증서 ACTIVE 확인. 서비스 DNS 변경 없음')


def release_refs(release, registries):
    from bastion_operations import checked_release
    checked_release(release)
    charts = registries['charts']
    images = [*release['images'].values(), release['externalSecrets']['image'],
              release['argocd']['image'], release['argocd']['redisImage']]
    require(all(re.fullmatch(r'[a-z0-9./_-]+@sha256:[0-9a-f]{64}', image) for image in images),
            '이미지 6개 모두 immutable digest가 필요합니다')
    require(release.get('redis_tls_compatible') is True and re.fullmatch(r'[0-9a-f]{40}', release.get('app_revision', '')),
            'Redis TLS 검증과 앱 source SHA가 필요합니다')
    require(all(re.fullmatch(r'[0-9]+\.[0-9]+\.[0-9]+', version)
                for version in (release['version'], release['argocd']['chartVersion'], release['externalSecrets']['version'])),
            '차트 고정 버전이 필요합니다')
    return [*images,
            charts + '/emr-gcp-dr:' + release['version'],
            charts + '/argo-cd:' + release['argocd']['chartVersion'],
            charts + '/external-secrets:' + release['externalSecrets']['version']]


def check_artifact(ref, metadata):
    digest = (metadata.get('image_summary') or {}).get('digest', '')
    require(re.fullmatch(r'sha256:[0-9a-f]{64}', digest), 'Artifact Registry digest 응답이 없습니다')
    require('@' not in ref or ref.split('@', 1)[1] == digest, '실제 이미지 digest가 릴리스와 다릅니다')
    return digest


def verify_release(operator, release):
    from gitops import check_gke_version
    check_gke_version(release['gke_version'])
    require(release['gke_version'] == operator.profile['dynamic']['gke_version'], 'GKE 버전 입력 불일치')
    registries = operator.outputs()['handoff']['value']['artifact_registry']
    refs = release_refs(release, registries)
    for ref in refs:
        require(any(ref.startswith(registry + '/') for registry in registries.values()), '다른 프로젝트 registry 차단')
        check_artifact(ref, operator.cloud('artifacts', 'docker', 'images', 'describe', ref))
    chart_repo = operator.cloud('artifacts', 'repositories', 'describe', operator.profile['repository_names']['charts'],
                               f'--location={operator.region}')
    require(chart_repo.get('dockerConfig', {}).get('immutableTags') is True, '차트 저장소의 immutable tags 설정이 필요합니다')
    versions = operator.cloud('container', 'get-server-config', f'--region={operator.region}')
    require(release['gke_version'] in versions.get('validMasterVersions', [])
            and release['gke_version'] in versions.get('validNodeVersions', []), '고정 GKE 버전을 현재 생성할 수 없습니다')
    image = operator.profile['dynamic']['bastion_image']
    match = re.fullmatch(r'projects/([a-z0-9-]+)/global/images/([a-z0-9-]+)', image)
    require(match and match[1] == operator.project, '고정 Bastion 이미지 프로젝트 불일치')
    live = operator.cloud('compute', 'images', 'describe', match[2])
    require(live.get('status') == 'READY' and live.get('deprecated', {}).get('state') not in ('OBSOLETE', 'DELETED'),
            'Bastion 이미지 사용 불가')
    print('이미지 6개·차트 3개 존재, 고정 GKE 버전·Bastion 이미지 확인 완료')


def sensitive_command(argv, payload=None):
    executable = shutil.which(argv[0])
    require(executable, 'gcloud를 PATH에서 찾지 못했습니다')
    env = dict(os.environ, CLOUDSDK_CORE_LOG_HTTP='false', CLOUDSDK_CORE_DISABLE_FILE_LOGGING='true')
    try:
        result = subprocess.run([executable, *argv[1:], '--verbosity=none'], input=payload, env=env,
                                capture_output=True, encoding='utf-8', timeout=120)
    except (OSError, subprocess.SubprocessError):
        raise ValueError('시크릿 명령 실행 실패; 원문은 출력·저장하지 않습니다') from None
    require(result.returncode == 0, '시크릿 API 실패; 권한·리소스를 확인하세요. 원문 출력·저장 없음')
    return result.stdout


def valid_ca(record):
    try:
        expiry = datetime.fromisoformat(record['expireTime'].replace('Z', '+00:00'))
        ssl.create_default_context(cadata=record['cert'])
        return expiry > datetime.now(timezone.utc)
    except (ValueError, KeyError, TypeError, ssl.SSLError):
        return False


def redis_secret(current, live, password):
    require(isinstance(current, dict) and all(isinstance(current.get(k), str) and current[k].strip()
            for k in ('MYSQL_USER', 'MYSQL_PASSWORD', 'JWT_SECRET')), '기존 DB·JWT 앱 시크릿을 먼저 준비하세요')
    require(live.get('state') == 'READY' and live.get('authEnabled') is True
            and live.get('transitEncryptionMode') == 'SERVER_AUTHENTICATION', 'Redis READY/AUTH/TLS 확인 실패')
    require(isinstance(password, str) and password.strip(), 'Redis AUTH 값이 없습니다')
    certs = sorted({r['cert'].strip() for r in live.get('serverCaCerts', []) if valid_ca(r)})
    require(certs, '유효한 Redis CA가 없습니다')
    return dict(current, SPRING_DATA_REDIS_PASSWORD=password.strip(), REDIS_CA_PEM='\n'.join(certs) + '\n')


def sync_redis_secret(operator, execute=False, command=sensitive_command):
    from cluster import matches_resource
    info = operator.outputs()['handoff']['value']
    require(info.get('redis'), 'foundation apply로 Redis를 먼저 생성하세요')
    secret = info['secrets']['app_secret_id']
    require(secret == operator.name + '-app', '앱 Secret ID 불일치')
    def cloud(*args, payload=None, raw=False):
        result = command(['gcloud', *args, f'--project={operator.project}', '--format=json'], payload)
        try:
            return result if raw else json.loads(result)
        except ValueError:
            raise ValueError('시크릿 API 응답 파싱 실패; 원문 비공개') from None
    def version():
        record = cloud('secrets', 'versions', 'describe', 'latest', f'--secret={secret}')
        number = record.get('name', '').rsplit('/', 1)[-1]
        require(number.isdigit() and record.get('state') == 'ENABLED', '활성 앱 시크릿 버전이 필요합니다')
        return number
    def access(number):
        # access returns payload text, not the API response envelope.
        text = command(['gcloud', 'secrets', 'versions', 'access', number,
                        f'--secret={secret}', f'--project={operator.project}'], None)
        try:
            return json.loads(text)
        except ValueError:
            raise ValueError('앱 시크릿이 JSON object 형식이 아닙니다; 원문 비공개') from None
    initial = version()
    current = access(initial)
    redis = operator.name + '-redis'
    live = cloud('redis', 'instances', 'describe', redis, f'--region={operator.region}')
    require(live.get('host') == info['redis']['host'] and live.get('port') == info['redis']['port']
            and matches_resource(live.get('authorizedNetwork'), info['network']), '현재 state와 Redis 연결 대상 불일치')
    auth = cloud('redis', 'instances', 'get-auth-string', redis, f'--region={operator.region}')
    merged = redis_secret(current, live, auth.get('authString'))
    if current == merged:
        print('Redis 시크릿이 현재 값과 동일합니다. 새 버전 생성 없음')
        return
    if not execute:
        print('DB·JWT·기타 필드를 유지하고 Redis AUTH·CA 두 필드 갱신 필요. --execute로 적용')
        return
    require(version() == initial and access(initial) == current, '앱 시크릿이 변경됐습니다. 최신 버전으로 재검토하세요')
    added = cloud('secrets', 'versions', 'add', secret, '--data-file=-', payload=json.dumps(merged, ensure_ascii=False))
    number = added.get('name', '').rsplit('/', 1)[-1]
    require(number.isdigit() and access(number) == merged and version() == number,
            '새 시크릿 버전 검증 실패 또는 동시 변경. 앱 활성화를 중단하세요')
    print('앱 시크릿 새 버전 검증 완료. DB·JWT 보존, 값 출력·파일 저장 없음. 기존 Pod는 별도 재시작 필요')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('operation', choices=('certificate', 'verify-release', 'redis-secret'))
    parser.add_argument('--config', default=str(ROOT / 'gcp/deployment/local.json'))
    parser.add_argument('--release')
    parser.add_argument('--zone-id')
    parser.add_argument('--aws-profile')
    parser.add_argument('--execute', action='store_true')
    parser.add_argument('--confirm-project')
    args = parser.parse_args()
    try:
        operator = LocalInputs(args.config)
        if args.execute:
            require(args.confirm_project == operator.project, '--confirm-project가 필요합니다')
        if args.operation == 'certificate':
            prepare_certificate(operator, args.zone_id, args.aws_profile, args.execute)
        elif args.operation == 'redis-secret':
            sync_redis_secret(operator, args.execute)
        else:
            require(args.release and not args.execute, '--release를 지정하세요. 릴리스 검사는 읽기 전용입니다')
            verify_release(operator, read_json(args.release))
        return 0
    except (ValueError, KeyError, TypeError, OSError, subprocess.SubprocessError):
        # Do not echo parsing/API errors from secret-related operations.
        if args.operation == 'redis-secret':
            print('중단: 앱 시크릿·Redis 상태/권한/형식을 확인하세요. 원문 비공개', file=sys.stderr)
        else:
            print('중단: ' + str(sys.exc_info()[1]), file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
