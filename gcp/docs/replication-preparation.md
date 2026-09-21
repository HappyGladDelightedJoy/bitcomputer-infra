# RDS → Cloud SQL 복제 준비

> 이 문서는 native external replication PoC의 과거 절차를 보존합니다. 현재 운영 설계는 `modules/35-dms`의 Google Database Migration Service continuous job을 사용하며, 아래 SQL Admin `verifyExternalSyncSettings`/`startExternalSync` 요청을 운영 경로에 사용하지 않습니다.

`scripts/replication.py`는 비밀 없는 로컬 JSON 증거를 검사하고 SQL Admin API 요청 **계획**만 만든다. 클라우드/DB 연결, 초기 적재, 복제 시작, 승격, 앱 활성화, DNS 변경 기능은 없다. 성공해도 `live_readiness_verified=false`다. 이번 작업에서는 PoC와 실측을 수행하지 않았다.

## 로컬 사용

`deployment/replication-input.json.example`을 Git에서 제외되는 `gcp/build/operator/` 아래로 복사하고 운영자가 확인한 값만 채운다. 예제의 `null`은 의도적으로 실패한다. Terraform state, 전체 output, 원본 API 응답, 암호, 토큰, 인증서, SQL 데이터는 입력하지 않는다. 허용 필드 밖의 값은 거부하며 진단에는 입력 값/경로를 출력하지 않는다. 산출물에는 URL과 제한된 요청 본문만 기록한다.

```powershell
New-Item -ItemType Directory -Force gcp/build/operator | Out-Null
Copy-Item gcp/deployment/replication-input.json.example gcp/build/operator/replication-input.json
# 복사한 입력의 미확인 항목을 확인한 사실로 채운 후 실행한다.
python gcp/scripts/replication.py --input gcp/build/operator/replication-input.json --output gcp/build/operator/replication-plan
```

출력 디렉터리는 존재하지 않아야 한다. 입력 검증 실패는 종료 코드 2이며 요청 파일을 생성하지 않는다. `--execute`는 없다. `verifyExternalSyncSettings.json`, `startExternalSync.json`은 각각 요청 body이고 `plan.json`에 POST URL이 있다. 토큰/헤더/실행 명령은 생성하지 않는다. start는 `skipVerification=false`이고 overwrite 옵션도 생성하지 않는다. 파일 시스템 쓰기 실패 시 일부 계획 파일만 남을 수 있으므로 오류가 난 디렉터리는 사용하지 않는다.

## 증거의 의미와 한계

원본 증거의 수집 시각과 담당자, 변경 이력은 별도 운영 기록에 남긴다. 이 도구는 증거의 진위·최신성을 확인하지 못한다. 실패 후 임의로 `true`로 바꾸지 않는다. 실제 실행 직전에 아래 내용을 다시 확인해야 한다.

| 입력/증거 | 확인할 내용 |
| --- | --- |
| project / replica / source / replica_master | Terraform 의도와 실제 GCP 식별자, 복제본의 masterInstanceName이 일치 |
| rds_endpoint / resolved_ipv4 / source_host | 같은 시점의 RDS writer endpoint DNS 단일 IPv4가 Terraform/source representation host와 일치, 포트는 이 도구 범위에서 3306 고정 |
| aws_cidrs / psa_cidr | 의도와 증거의 CIDR 일치, AWS 사설 범위 안의 source IPv4, PSA와 비중첩 |
| vpn_forward_verified / vpn_return_psa_verified / firewall_3306_verified | GCP→AWS VPN 경로, **PSA 범위로 돌아오는** AWS 경로, BGP 광고와 PSA 피어링 custom route 교환, SG/NACL/방화벽 3306 및 반환 트래픽 |
| log_bin / binlog_format / backup_retention_days / binlog_retention_hours | binlog 활성, ROW, RDS 자동 백업 보존 >0, 초기 적재+중단+재시도 여유보다 긴 binlog 보존 |
| tls_trust_verified | 신뢰할 RDS CA와 TLS 연결 검증, 만료 및 인증서 검증 방식 확인; IP 연결 시 인증서 호스트 검증 문제도 확인 |
| version_compatible / external_replica_configured / target_empty / replication_not_started | 지원 버전 조합, 실제 외부 source에 연결된 복제본, 사용자 데이터 없는 초기 대상, 아직 복제 미시작 |

`required_retention_hours`의 48은 예시 예산이며 보장값이 아니다. 운영 데이터 크기와 전송 용량으로 정한다. 네트워크 검사는 RFC1918 IPv4만 지원하고 단일 DNS A 레코드를 요구한다. 설정 일치와 운영자 확인은 live 연결 검사와 다르다. API 검증 응답의 errors는 해결하고 warnings는 운영자가 검토해야 한다.

## 적재 방식과 권한

| method | 준비 상태 | 복제 계정 권한 |
| --- | --- | --- |
| managed_import | Cloud SQL이 초기 dump/import 수행. GTID=ON 필수 아님. `dump_prepared=false`이며 기존 dumpFilePath가 없는지 확인 | RDS 연속 복제용 `REPLICATION SLAVE`, `EXECUTE`, `SELECT`, `SHOW VIEW`, `REPLICATION CLIENT`, `RELOAD`, `TRIGGER`, `LOCK TABLES` |
| dump_file | GTID=ON 필수. 일관된 dump를 GCS에 준비하고 source representation의 dumpFilePath 및 Cloud SQL 접근 권한까지 확인한 경우만 `dump_prepared=true`. 대상은 import 전 빈 상태 | 연속 복제 계정의 `REPLICATION SLAVE`, `EXECUTE`. dump 생성 계정에는 별도의 SELECT/SHOW VIEW/TRIGGER 및 사용 옵션에 따른 RELOAD/LOCK TABLES 등이 필요 |

`dump_prepared`는 단순 파일 존재가 아니라 올바른 source/범위/GTID의 dump, GCS 접근, dumpFilePath 설정을 확인했다는 진술이다. 도구는 dump 내용과 경로를 받거나 검증하지 않는다. 두 방식 모두 초기 적재 중 DDL 변경을 제한하는 운영 계획이 필요하다. 이미 데이터가 있는 standalone primary를 `sql_role` 플래그 변경만으로 빈 외부 복제본으로 바꾸거나 초기 데이터/GTID를 보장할 수 없다. 기존 DB의 재구성과 데이터 이관은 별도 작업이다.

RDS 파라미터 그룹의 binlog 설정, 백업/보존, 전용 최소 권한 계정과 접속 호스트 제한, CA 준비는 추후 운영자가 수행한다. RDS에서 mysql.user 직접 변경 등 일반 MySQL 절차를 그대로 실행하지 말고 지원되는 RDS 관리 방식을 사용한다. 이 도구는 계정 생성·GRANT·파라미터 변경 SQL을 실행하지 않는다.

## 실제 복제 DB 범위

선택 DB 복제는 source representation의 `onPremisesConfiguration.selectedObjects`를 사전에 설정하고 확인해야 한다. `source_selected_databases`에 그 설정의 DB 목록을 기록하고 `source_scope_verified=true`를 선언한다. 요청한 `databases`와 정확히 일치해야 한다. **verify 요청에 selectedObjects를 넣는 것만으로 실제 복제 범위는 설정되지 않는다. start 요청에는 selectedObjects 필드가 없다.**

source 선택 목록이 비어 있다면 모든 사용자 DB를 복제하는 의미다. 이 경우 `all_user_databases_confirmed=true`, 완전한 `user_database_inventory`와 요청 DB 목록의 일치를 요구한다. 시스템 DB는 제외한다. 선택 DB 이름에서 `_`, `%`, 쉼표를 지원하지 않으므로 이 도구는 영문자로 시작하는 영문/숫자 이름만 허용한다. 현재 `bitcomputer`는 이 범위다. 다른 이름은 별도 설계가 필요하다.

현재 Terraform의 legacy source representation 리소스는 selectedObjects 입력이 없고 속성 갱신은 provider에서 ForceNew다. 수동 API로 범위를 설정하려면 Terraform 소유권/상태 정합성과 후속 plan을 별도 검토한다. 도구는 source 생성·수정·삭제 요청을 만들지 않는다. RDS 장애조치 후 endpoint IP가 바뀌면 DNS→새 private IP→AWS/PSA 경로→source host 증거를 갱신하되 Terraform apply로 source를 자동 삭제/재생성하지 않는다. 복제 중단 영향과 provider 제약을 검토한 수동 변경 절차가 먼저다.

## 읽기 전용 source SQL 템플릿

다음은 추후 승인된 점검을 위한 템플릿이며 여기서는 실행하지 않았다. 복제 계정으로 확인하고 결과 중 필요한 사실만 JSON으로 옮긴다. SHOW GRANTS 결과에는 계정 정보가 있을 수 있으므로 원문을 저장하지 않는다.

```sql
SELECT @@version, @@global.binlog_format, @@global.log_bin,
       @@global.gtid_mode, @@global.enforce_gtid_consistency;
SHOW GRANTS FOR CURRENT_USER;
SHOW DATABASES;
CALL mysql.rds_show_configuration;
```

[`rds_show_configuration`](https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/mysql-stored-proc-configuring.html)은 구성 조회용 프로시저다. 결과의 binlog retention hours를 확인한다. 버전/권한에 따라 조회가 제한되면 관리자 점검 결과를 사용한다. 백업 보존일, DNS, VPN/PSA, TLS, Cloud SQL source/replica 설정은 이 SQL로 확인되지 않으므로 별도 증거가 필요하다.

## 지연 측정 계획 — 미실행

추후 승인된 격리 PoC에서 한 관측 프로세스의 monotonic clock을 사용한다. 합성 row에 run ID, 순번, 랜덤 payload checksum을 넣어 source에 commit하고 **commit 성공 응답을 받은 시점**을 기록한다. 같은 프로세스가 대상의 새 트랜잭션/새 읽기로 해당 순번과 checksum이 처음 보인 시각을 기록하여 차이를 계산한다. polling 간격과 네트워크 왕복 시간이 포함된 관측 지연이며 서로 다른 DB 서버 시계는 비교하지 않는다.

측정 구간·건수·부하·poll 간격·timeout을 사전에 고정하고 p50/p95/p99/max, timeout/미수신/중복/역순 수, checksum 불일치 및 연결·복제 오류를 함께 보고한다. commit 실패/불명확 건은 성공 지연 표본과 분리하고 timeout을 버려서 백분위가 좋아 보이게 하지 않는다. Cloud SQL replication lag와 IO/SQL thread 오류도 함께 관측한다. 정리와 재시도는 승인된 PoC 범위에서만 한다. 현재 측정 초 수나 RPO 달성 결과는 없다.

참고: [managed import](https://docs.cloud.google.com/sql/docs/mysql/replication/managed-import-replication-from-external), [dump file](https://docs.cloud.google.com/sql/docs/mysql/replication/dump-file-replication-from-external), [source/replica 설정](https://docs.cloud.google.com/sql/docs/mysql/replication/configure-replication-from-external), [verify API](https://docs.cloud.google.com/sql/docs/mysql/admin-api/rest/v1/projects.instances/verifyExternalSyncSettings), [start API](https://docs.cloud.google.com/sql/docs/mysql/admin-api/rest/v1/projects.instances/startExternalSync).
