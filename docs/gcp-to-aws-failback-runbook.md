# GCP → AWS failback runbook

이 절차는 GCP DR 서비스가 쓰기를 처리한 뒤 AWS가 복구된 상황을 대상으로 한다.
GCP 제거는 포함하지 않는다. Route 53 변경과 AWS 쓰기 허용은 사람 승인 뒤에만 한다.

## 1. AWS target 준비

1. AWS 클러스터를 복구하기 전에 GitOps에 `failback.targetReady=false`,
   `seed.data.enabled=false`, `seed.xray.enabled=false`를 반영한다. 첫 Argo CD sync도 이
   상태여야 하며, AWS Deployment·Service·HPA·PDB·seed Job이 없는 것을 확인한다.
2. prod plan에서 삭제·교체가 없는지 확인한다.
3. `prepare_gcp_failback=true`, `enable_gcp_failback_dms=false`로 apply한다.
   이 단계는 RDS `local_infile=1`, 고정 EFS access point, DMS target secret metadata를 준비한다.
4. `terraform output -json gcp_failback_dms`의 `target_secret_arn`에 다음 JSON 값을 수동 등록한다.
   비밀번호는 RDS 관리형 secret에서 읽되 터미널·파일·state에 남기지 않는다.

   ```json
   {"username":"...","password":"...","serverName":"RDS_ENDPOINT","port":3306}
   ```

5. Cloud SQL source도 같은 키 형식으로 별도 AWS secret에 등록한다. ARN만 tfvars의
   `gcp_failback_source_secret_arn`에 넣는다.
6. Terraform handoff로 `storage.efs.accessPoints.images/certificates`를 갱신한다.
   기존 동적 `images-storage` PVC가 존재하면 AWS 앱 차단을 다시 확인한 뒤 PVC를
   삭제해 고정 access point PV/PVC로 재생성한다. 데이터 원본은 다음 단계에서
   GCP Filestore로부터 복사하며 기존 동적 EFS 경로를 새 경로로 재사용하지 않는다.

## 2. 사전 전체 복사와 DMS 생성

1. GCP bastion에서 `gcp/scripts/failback_files.py --phase precopy`를 먼저 dry-run한다.
2. 출력의 source/target과 VPN route를 확인하고 `--execute --confirm-target EFS_IP:/`로
   실행한다. Source Filestore는 read-only로 mount한다.
3. `scripts/failback_schema.py`가 제시한 `--no-data` dump를 검토해 빈 AWS target에
   스키마만 준비한다. `INSERT`, `DROP DATABASE`, `CREATE DATABASE`가 있으면 중단한다.
4. `enable_gcp_failback_dms=true`로 apply한다. DMS task는
   `full-load-and-cdc`로 생성되지만 `start_replication_task=false`라 자동 시작하지 않는다.
5. `scripts/failback_db.py test-source`와 `test-target`을 실행하고 두 연결이 성공한 뒤
   `start`를 실행한다.

## 3. 쓰기 중지와 최종 동기화

1. GCP 앱에서 신규 쓰기를 차단하고 진행 중 요청·비동기 작업을 끝낸다.
2. write-fence 시각과 근거를 `gcp/deployment/failback-evidence.json`에 기록한다.
3. DMS CDC source/target latency가 5초 이하이고 변화가 더 없는지 확인한다.
4. `failback_files.py --phase final --write-fence-evidence ... --project PROJECT_ID`를 실행한다. 이 단계만
   target의 삭제 항목을 반영하며, 완료 후 양쪽 파일 manifest SHA-256을 비교한다.
5. DMS task를 stop하고 아래 원본 증적을 각각 보관한다.
   - `aws dms describe-replication-tasks` 결과: full load 진행률과 table error
   - `aws dms describe-table-statistics` 결과: table별 validation failed/pending
   - CloudWatch `AWS/DMS`의 `CDCLatencySource`, `CDCLatencyTarget` 최신값

## 4. 검증과 AWS 활성화

1. DMS row validation에서 failed/pending record가 0인지 확인한다.
2. `mysql_config_editor`로 RDS 읽기 전용 계정의 `failback-target` login-path를 만든 뒤
   `scripts/failback_business.py`를 dry-run하고 `--execute --confirm-host RDS_ENDPOINT`로 실행한다.
   환자-접수-진료-처방-진단서·비동기 작업 관계의 orphan count JSON을 보관한다.
3. `scripts/failback_validate.py`에 DMS task 원본 JSON(`--dms`), table 통계 원본
   JSON(`--dms-tables`), 두 CDC latency 값, 업무 관계·파일 evidence를 넣는다.
   스크립트는 누락값을 0으로 간주하지 않으며, full load 100%, table error 0,
   validation failed/pending 0, 두 latency 5초 이하를 모두 요구한다.
4. AWS GitOps가 여전히 `failback.targetReady=false`이고 앱 Service·Pod가 없는지 재확인한다.
5. 검증 완료 후 `seed.data.enabled=false`, `seed.xray.enabled=false`를 유지한 채
   `failback.targetReady=true`로 AWS 앱을 기동한다.
   `SPRING_JPA_HIBERNATE_DDL_AUTO=validate`, `SPRING_SQL_INIT_MODE=never`를 유지한다.
6. AWS 내부 smoke test와 핵심 업무 저장·재조회 검증을 통과시킨다.

## 5. Route 53 전환

1. `gcp/scripts/dr_readiness.py`로 최근 1시간 내 증거와 사람 승인을 검사해 결과를 저장한다.
2. 현재 GCP A record를 JSON으로 저장한다. 이 파일은 즉시 rollback 입력이다.
3. `scripts/route53_cutover.py`를 dry-run한다. 현재 IP, AWS CloudFront CNAME,
   DELETE→CREATE change batch를 확인한다.
4. `--execute --confirm-record`로 실행한다. 스크립트는 atomic change가 `INSYNC`가
   될 때까지 기다리고 rollback change batch를 출력한다.
5. AWS 쓰기와 외부 핵심 업무를 다시 검사한다. 실패하면 출력된 rollback batch로
   GCP A record를 복원하고 GCP write fence 해제를 별도 승인한다.

## 중단 기준

- DMS validation failed/pending가 0이 아님
- CDC latency가 5초를 넘거나 계속 증가함
- 업무 관계 orphan count가 1 이상임
- Filestore/EFS manifest가 다름
- AWS smoke test 또는 저장 후 재조회가 실패함
- 현재 Route 53 값이 검토한 GCP IP와 다름

어느 하나라도 해당하면 Route 53과 AWS 쓰기를 변경하지 않는다.
