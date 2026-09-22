"""Download two explicitly selected publisher receipts and verify a local release."""
import argparse
import hashlib
import io
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import zipfile

from common import read_json, write_json
from local_contract import require
from local_inputs import LocalInputs, ROOT
from preparation import check_artifact, release_refs, verify_release
from release_inputs import build_release

ARTIFACTS = {'emr': 'gcp-dr-published-digests', 'gitops': 'gcp-platform-published-digests'}
MAX_ARCHIVE = 2 * 1024 * 1024
MAX_RECEIPT = 1024 * 1024


def github_api(path, binary=False):
    executable = shutil.which('gh')
    require(executable, 'gh를 PATH에서 찾지 못했습니다')
    result = subprocess.run([executable, 'api', '--hostname', 'github.com', path],
                            capture_output=True, timeout=120)
    require(result.returncode == 0, 'GitHub 조회 실패: gh 인증·저장소 Actions 읽기 권한·Artifact 보존 기간을 확인하세요')
    if binary:
        require(len(result.stdout) <= MAX_ARCHIVE, '게시 결과 ZIP 크기 제한 초과')
        return result.stdout
    return json.loads(result.stdout.decode('utf-8-sig'))


def read_receipt(payload):
    require(len(payload) <= MAX_ARCHIVE, '게시 결과 ZIP 크기 제한 초과')
    try:
        with zipfile.ZipFile(io.BytesIO(payload)) as zipped:
            matches = [item for item in zipped.infolist() if item.filename == 'published.json']
            require(len(matches) == 1, 'Artifact 루트에 published.json 하나가 필요합니다')
            entry = matches[0]
            require(entry.file_size <= MAX_RECEIPT and not entry.flag_bits & 1,
                    '게시 결과 JSON 크기/암호화 오류')
            # ZIP을 디스크에 풀거나 포함된 스크립트를 실행하지 않습니다.
            value = json.loads(zipped.read(entry).decode('utf-8-sig'))
            require(isinstance(value, dict), '게시 결과는 JSON object여야 합니다')
            return value
    except (zipfile.BadZipFile, UnicodeError, RuntimeError) as exc:
        raise ValueError('게시 결과 ZIP/UTF-8 형식 오류') from exc


def fetch_receipt(profile, kind, run_id, api):
    require(re.fullmatch(r'[1-9][0-9]*', str(run_id)), '명시적인 숫자 workflow run ID가 필요합니다')
    repository = profile['github']['repositories'][kind]
    repo = repository['name']
    require(re.fullmatch(r'[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+', repo), 'GitHub 저장소 이름 오류')
    prefix = f'repos/{repo}/actions'
    run = api(f'{prefix}/runs/{run_id}')
    require(str(run.get('id')) == str(run_id) and run.get('status') == 'completed'
            and run.get('conclusion') == 'success', f'{kind}: 완료·성공한 실행만 사용할 수 있습니다')
    require(run.get('event') == 'workflow_dispatch' and run.get('head_branch') == 'main'
            and run.get('path') == '.github/workflows/gcp-artifacts.yml',
            f'{kind}: main의 GCP 게시 workflow 실행이 필요합니다')
    actual = run.get('repository') or {}
    require(actual.get('full_name', '').lower() == repo.lower()
            and str(actual.get('id')) == str(repository['id'])
            and str((actual.get('owner') or {}).get('id')) == str(profile['github']['owner_id'])
            and str((run.get('head_repository') or {}).get('id')) == str(repository['id']),
            f'{kind}: 저장소·조직 ID 또는 source 저장소가 다릅니다')
    sha = run.get('head_sha', '')
    require(re.fullmatch(r'[0-9a-f]{40}', sha), '게시 실행 source SHA 오류')
    artifacts, page = [], 1
    while True:
        suffix = '' if page == 1 else f'&page={page}'
        listing = api(f'{prefix}/runs/{run_id}/artifacts?per_page=100{suffix}')
        batch = listing['artifacts']
        artifacts.extend(batch)
        if len(artifacts) >= listing['total_count']:
            break
        require(batch and page < 10, 'Artifact 목록이 불완전하거나 너무 큽니다')
        page += 1
    matches = [item for item in artifacts if item['name'] == ARTIFACTS[kind]]
    require(len(matches) == 1 and matches[0].get('expired') is False,
            f'{kind}: 게시 Artifact가 없거나 중복·만료됐습니다')
    artifact = matches[0]
    source = artifact.get('workflow_run') or {}
    require(str(source.get('id')) == str(run_id) and source.get('head_sha') == sha,
            'Artifact의 실행 ID/source SHA가 다릅니다')
    require(isinstance(artifact.get('id'), int) and artifact['id'] > 0
            and 0 < artifact.get('size_in_bytes', 0) <= MAX_ARCHIVE, '게시 Artifact 크기/ID 오류')
    payload = api(f"{prefix}/artifacts/{artifact['id']}/zip", binary=True)
    digest = 'sha256:' + hashlib.sha256(payload).hexdigest()
    require(artifact.get('digest') == digest, '게시 Artifact SHA-256 검증 실패')
    receipt = read_receipt(payload)
    if kind == 'emr':
        require(set(receipt) == {'frontend', 'spring-boot'}
                and all(isinstance(item, dict) and item.get('source_sha') == sha for item in receipt.values()),
                '앱 게시 결과가 선택한 실행의 commit과 다릅니다')
    return receipt, {'repository': repo, 'run_id': int(run_id), 'run_attempt': run.get('run_attempt'),
                     'source_sha': sha, 'artifact_id': artifact['id'], 'artifact_digest': digest}


def fetch_release(profile, app_run, platform_run, api=github_api):
    print(f'EMR 게시 실행 {app_run}: 출처·Artifact 확인')
    app, app_source = fetch_receipt(profile, 'emr', app_run, api)
    print(f'GitOps 게시 실행 {platform_run}: 출처·Artifact 확인')
    platform, platform_source = fetch_receipt(profile, 'gitops', platform_run, api)
    return build_release(profile, app, platform), {
        'schema_version': 1, 'runs': {'emr': app_source, 'gitops': platform_source},
        'charts': {record['ref']: record['digest'] for record in platform['charts']}}


def verify_selected_release(operator, release, sources):
    verify_release(operator, release)
    registries = operator.outputs()['handoff']['value']['artifact_registry']
    expected = {ref for ref in release_refs(release, registries) if '@' not in ref}
    require(set(sources['charts']) == expected, '게시 결과와 릴리스의 차트 목록이 다릅니다')
    for ref, digest in sources['charts'].items():
        require(re.fullmatch(r'sha256:[0-9a-f]{64}', digest), '게시 차트 digest 형식 오류')
        actual = check_artifact(ref, operator.cloud('artifacts', 'docker', 'images', 'describe', ref))
        require(actual == digest, f'게시 결과와 실제 차트 digest가 다릅니다: {ref}')


def save_release(operator, release, sources, out, verify=verify_selected_release):
    out = Path(out)
    provenance = out.with_name(out.stem + '.sources.json')
    out.parent.mkdir(parents=True, exist_ok=True)
    lock = out.with_name(out.name + '.lock')
    try:
        descriptor = os.open(lock, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        raise ValueError(f'릴리스 준비 잠금이 있습니다: {lock}. 실행 중인 작업을 확인하세요') from None
    try:
        with os.fdopen(descriptor, 'w') as stream:
            stream.write(str(os.getpid()))
        pairs = ((provenance, sources), (out, release))
        def check_existing():
            for path, value in pairs:
                require(not path.exists() or read_json(path) == value,
                        f'기존 파일과 다릅니다. 덮어쓰지 않습니다: {path}. 새 --out 경로로 검토하세요')
        check_existing()
        print('GCP 이미지·차트·GKE 버전·Bastion 이미지 검증')
        verify(operator, release, sources)
        check_existing()
        # 같은 실행 재시도는 검증만 수행하고 기존 파일을 그대로 둡니다.
        for path, value in pairs:
            if not path.exists():
                write_json(path, value)
        require(all(read_json(path) == value for path, value in pairs), '릴리스 저장 중 내용이 변경됐습니다')
    finally:
        lock.unlink()
    print(f'릴리스 준비 완료: {out}; 게시 실행 증거: {provenance}')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--app-run', required=True)
    parser.add_argument('--platform-run', required=True)
    parser.add_argument('--config', default=str(ROOT / 'gcp/deployment/local.json'))
    parser.add_argument('--out', default=str(ROOT / 'gcp/deployment/release.json'))
    parser.add_argument('--confirm-redis-tls', action='store_true')
    args = parser.parse_args()
    try:
        require(args.confirm_redis_tls, '게시 앱의 Redis AUTH/TLS 호환 검사 결과를 확인하세요')
        operator = LocalInputs(args.config)
        release, sources = fetch_release(operator.profile, args.app_run, args.platform_run)
        save_release(operator, release, sources, args.out)
        return 0
    except (ValueError, KeyError, TypeError, OSError, subprocess.SubprocessError) as exc:
        print(f'중단: {exc}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
