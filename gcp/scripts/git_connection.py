#!/usr/bin/env python3
"""Manage the Git proxy flag not exposed by google provider 7.46.1."""
import argparse
import sys

from common import ConfigError, CommandError, read_json, require, run_json


def validate_connection(info, connection, repository):
    require(connection.get('installationState', {}).get('stage') == 'COMPLETE', '콘솔에서 GitHub App 설치·연결 승인이 필요합니다')
    require(connection.get('gitProxyConfig', {}).get('enabled') is True, 'Developer Connect Git proxy가 비활성입니다')
    require(repository.get('cloneUri') == info['repository_url'], '다른 GitHub 저장소에 연결됐습니다')
    require(repository.get('gitProxyUri') == info['proxy_url'], '실제 Git proxy URI와 Terraform handoff가 다릅니다')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--terraform-output', required=True)
    parser.add_argument('--enable', action='store_true')
    parser.add_argument('--confirm-project')
    args = parser.parse_args()
    try:
        info = read_json(args.terraform_output)['gitops_handoff']['value']
        require(isinstance(info, dict) and info['repository_enabled'], 'Terraform connection/link apply가 필요합니다')
        flags = [f"--project={info['project_id']}", f"--location={info['region']}", '--format=json']
        if args.enable:
            require(args.confirm_project == info['project_id'], '--confirm-project가 일치해야 합니다')
            run_json(['gcloud', 'developer-connect', 'connections', 'update', info['connection'],
                      '--git-proxy-config-enabled', '--quiet', *flags])
        connection = run_json(['gcloud', 'developer-connect', 'connections', 'describe', info['connection'], *flags])
        repository = run_json(['gcloud', 'developer-connect', 'connections', 'git-repository-links', 'describe',
                               info['repository'], f"--connection={info['connection']}", *flags])
        validate_connection(info, connection, repository)
        print('GitHub 설치 승인·Git proxy 활성화·repository URI 확인 완료. VPC 내부 읽기는 bootstrap 후 별도 확인합니다.')
        return 0
    except (ConfigError, CommandError, KeyError, TypeError, OSError) as exc:
        print(f'중단: {exc}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
