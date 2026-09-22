"""Read-only Argo/ESO/Gateway and HTTPS checks, matching AWS smoke scope."""
import argparse
import ipaddress
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time

from common import CommandError, kube_context, read_config, run_json, validate_config
from local_contract import require
from local_inputs import LocalInputs, ROOT
from wait_sync import pending_applications


def has_condition(conditions, kind, generation=None):
    return any(c.get('type') == kind and c.get('status') == 'True'
               and (generation is None or c.get('observedGeneration', 0) >= generation) for c in conditions)


def inspect_resources(applications, secrets, gateways, routes):
    pending = pending_applications(applications)
    require(not pending, 'Argo Application 동기화 미완료: ' + ' | '.join(pending))
    app_secret = next((s for s in secrets.get('items', []) if s.get('metadata', {}).get('name') == 'emr-dr'), {})
    require(has_condition(app_secret.get('status', {}).get('conditions', []), 'Ready'), '앱 ExternalSecret Ready 확인 실패')
    gateway_names = set()
    for gateway in gateways.get('items', []):
        metadata = gateway['metadata']
        gateway_names.add(metadata['name'])
        require(all(has_condition(gateway.get('status', {}).get('conditions', []), kind, metadata['generation'])
                    for kind in ('Accepted', 'Programmed')), 'Gateway Accepted/Programmed 미완료')
    require(gateway_names and routes.get('items'), 'Gateway/HTTPRoute가 없습니다')
    for route in routes['items']:
        parents = [p for p in route.get('status', {}).get('parents', [])
                   if p.get('parentRef', {}).get('name') in gateway_names]
        require(parents and all(all(has_condition(p.get('conditions', []), kind, route['metadata']['generation'])
                    for kind in ('Accepted', 'ResolvedRefs')) for p in parents), 'HTTPRoute 연결 미완료')
    return True


def inspect_http(request):
    status, _, headers = request('/')
    require(status == 307 and headers.get('location', '').endswith('/login'), '/ 로그인 redirect 검사 실패')
    status, body, _ = request('/login')
    require(status == 200 and 'BitComputer EMR' in body, '/login 화면 검사 실패')
    status, _, _ = request('/api/csrf')
    require(status == 401, '/api/csrf Origin 검사 실패: 예상 응답 401')
    return True


def curl_command(domain, address, path, headers, body):
    require(re.fullmatch(r'[a-z0-9](?:[a-z0-9.-]*[a-z0-9])?\.[a-z]{2,}', domain or ''), 'HTTPS 도메인 형식 오류')
    ip = ipaddress.ip_address(address)
    require(ip.version == 4 and ip.is_global, 'GCP 글로벌 진입점 IPv4가 필요합니다')
    require(path in ('/', '/login', '/api/csrf'), '허용하지 않는 HTTP 검사 경로')
    return ['curl', '--disable', '--silent', '--show-error', '--noproxy', '*', '--max-time', '20', '--connect-timeout', '5',
            '--resolve', f'{domain}:443:{address}', '--header', f'Origin: https://{domain}',
            '--header', 'User-Agent: bitcomputer-smoke', '--dump-header', str(headers), '--output', str(body),
            '--write-out', '%{http_code}', f'https://{domain}{path}']


def http_check(operator):
    edge = operator.outputs()['service_handoff']['value']
    address = operator.cloud('compute', 'addresses', 'describe', edge['address_name'], '--global')
    require(address.get('address') == edge.get('address'), '현재 state와 GCP 진입점 IP 불일치')
    curl = shutil.which('curl')
    require(curl, '로컬 curl이 필요합니다')
    with tempfile.TemporaryDirectory(prefix='emr-https-smoke-') as directory:
        headers, body = Path(directory) / 'headers', Path(directory) / 'body'
        def request(path):
            command = curl_command(edge['domain'], edge['address'], path, headers, body)
            command[0] = curl
            completed = subprocess.run(command, capture_output=True, encoding='utf-8', timeout=25)
            require(completed.returncode == 0, 'GCP HTTPS 연결/TLS 검증 실패')
            parsed = {}
            for line in headers.read_text(encoding='utf-8', errors='replace').splitlines():
                if ':' in line:
                    key, value = line.split(':', 1)
                    parsed[key.lower()] = value.strip()
            return int(completed.stdout), body.read_text(encoding='utf-8', errors='replace'), parsed
        for attempt in range(3):
            try:
                inspect_http(request)
                print('GCP IP 직접 연결: TLS·로그인 화면·Origin 검사 통과. DNS 변경/실제 로그인 없음')
                return
            except (ValueError, subprocess.SubprocessError):
                if attempt == 2:
                    raise
                print('HTTPS 준비 대기: 20초 후 재검사')
                time.sleep(20)


def cluster_check(config, kubeconfig):
    config = validate_config(config)
    namespace = config['kubernetes']['namespace']
    def get(resource, ns):
        return run_json(['kubectl', f'--context={kube_context(config)}', f'--kubeconfig={kubeconfig}',
                         '--request-timeout=30s', '-n', ns, 'get', resource, '-o=json'])
    inspect_resources(get('applications.argoproj.io', 'argocd'), get('externalsecrets.external-secrets.io', namespace),
                      get('gateways.gateway.networking.k8s.io', namespace), get('httproutes.gateway.networking.k8s.io', namespace))
    print('Argo·앱 ESO·Gateway·HTTPRoute 상태 확인 완료. 업무 데이터 검증은 별도')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('operation', choices=('http', 'cluster'))
    parser.add_argument('--config', default=str(ROOT / 'gcp/deployment/local.json'))
    parser.add_argument('--kubeconfig')
    args = parser.parse_args()
    try:
        if args.operation == 'http':
            http_check(LocalInputs(args.config))
        else:
            require(args.kubeconfig and Path(args.kubeconfig).is_file(), '전용 kubeconfig가 필요합니다')
            cluster_check(read_config(args.config), args.kubeconfig)
        return 0
    except (ValueError, KeyError, TypeError, OSError, CommandError, subprocess.SubprocessError) as exc:
        print('검사 실패: ' + str(exc), file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
