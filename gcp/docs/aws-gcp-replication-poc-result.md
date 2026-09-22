# AWS–GCP 복제 PoC 결과 — 2026-09-20

`feat/gcp-dr-pilot-light`의 코드로 AWS VPN 연결을 추가하고, 실제 RDS → Cloud SQL 초기 적재와 CDC를 확인했다. AWS 계정은 `987622176301`, GCP 프로젝트는 `kdt4-4`다. main, DNS, 기존 앱 DB 연결은 변경하지 않았다. PR·push·merge는 하지 않았다.

## 실제 결과

| 확인 항목 | 결과 |
|---|---|
| AWS VPN 2개 / 터널 4개 | 4개 모두 UP, 각 터널이 GCP 경로 4개 수신 |
| GCP HA VPN / BGP | 4개 모두 UP / Established, AWS `10.0.0.0/16` 학습 |
| Cloud SQL → RDS | private IP, TCP 3306, TLS; 관리형 사전 검증 오류 없음 |
| 검증 복제본 | `emr-poc-0920-cdc-mysql`, REGIONAL, private IP `10.90.0.4`, 공인 IP 없음 |
| 초기 적재 | `emrreplicationpoc.markers` 10행 확인 |
| CDC | INSERT 10회 + UPDATE 10회 + DELETE 10회, 30/30 반영 |
| 관측 지연 | p50 **0.141초**, p95 **0.218초**, 최대 **0.359초** |
| 최종 데이터 | source/replica 전체 marker 행 일치, 최종 10행 |
| 복제 상태 | IO/SQL 스레드 Yes, 오류 코드 0, 확인 시점 `Seconds_Behind_Source=0` |
| 범위 검증 | `Replicate_Wild_Do_Table=emrreplicationpoc.%`; 업무 DB 없음 |
| 기존 앱 | GCP frontend 2/2, spring-boot 2/2 Ready 유지 |
| Terraform | AWS prod·GCP DR 최종 saved plan 모두 리소스 변경 0건 |

측정은 한 로컬 클라이언트가 AWS commit 응답을 받은 뒤 GCP에서 해당 행의 변경을 처음 읽기까지다. 단조 시계를 사용했고, 100ms 폴링과 SSM/IAP 조회 지연이 포함된다. 샘플 30개의 소규모 PoC 결과이며 실제 부하에서의 지속 RPO 보장값이 아니다. 초기 적재·복제 시작 operation은 13:35:36~13:39:07 UTC였으며 서비스 전체 DR 복구 시간으로 해석하지 않는다.

[비밀값을 제외한 측정·상태·plan 증거](evidence/aws-gcp-replication-20260920.json)

## 코드와 통신 경로

Cloud SQL이 VPN을 통해 RDS에 접속해 초기 데이터를 읽고 binlog 변경을 계속 가져온다.

```text
Cloud SQL replica (PSA 10.90.0.0/16)
  → PSA peering / Cloud Router
  → GCP HA VPN → AWS Site-to-Site VPN / VGW
  → RDS security group (PSA → TCP 3306)
  → RDS MySQL (ROW binlog)

RDS 응답 → AWS data route table의 10.90.0.0/16 반환 경로 → VPN → Cloud SQL
```

| 위치 | 추가·보완 내용 |
|---|---|
| `modules/25-vpn` | VGW, Customer Gateway 2개, VPN 연결 2개·터널 4개, data 반환 경로, 비밀값 없는 GCP handoff |
| `environments/prod/25-gcp-vpn-variables.tf`, `32-gcp-vpn.tf` | 기존 prod 모듈 방식으로 VPN 입력·호출·출력 연결. 기본 비활성 |
| `modules/20-security` | Cloud SQL PSA에서 RDS 3306으로만 허용. 기존 app CIDR 및 Redis/MQ/EFS 접근 범위 유지 |
| `modules/30-data` | 외부 복제 사용 시 ROW binlog 명시, 백업 보관 설정 검사 |
| `gcp/modules/30-data` | SQL/Redis 실제 zone 보존 옵션, source 비밀번호 길이 제한, replica 생성 시 maintenance window 제외 |
| `gcp/environments/dr/32-replication-validation.tf` | 기존 primary와 분리한 선택적 HA 검증 replica·source·root 계정 |
| `gcp/scripts/replication_poc.py` | 계정·DB·범위·TLS 검증, 합성 DB 준비, 초기 적재 시작, 변경 지연·무결성 측정 |

새 NAT나 인터넷 기본 경로는 추가하지 않았다. VPN의 공인 종단은 IKE/IPsec 통신용이고, 워크로드의 일반 인터넷 egress를 제공하지 않는다. VGW 방식이라 네 터널이 UP이어도 ECMP 부하 분산을 의미하지 않는다.

## 발생한 문제와 코드 수정

| 현상 | 원인 | 반영 |
|---|---|---|
| 기존 SQL/Redis zone 변경·교체가 plan에 나타남 | 기존 자동 선택 zone이 Bastion zone과 달랐음 | `sql_primary_zone`, `redis_primary_zone`을 추가하고 실제 기존 zone으로 입력. 삭제 방지 우회 없음 |
| source 생성 API가 비밀번호를 거절 | 생성한 전용 비밀번호가 49자로 Cloud SQL source의 최대 32자를 초과 | Terraform 최대 32자 검증, 준비 스크립트 16~32자 검사, 전용 계정만 31자로 재설정 |
| replica 생성 API가 maintenance window를 거절 | 공통 모듈이 primary·replica 양쪽에 설정을 보냄 | primary에만 해당 블록을 생성. 실패 재현 후 회귀 테스트 통과 |
| 측정 중 로컬 MySQL 접속 시간 초과 | 로컬 IAP SSH 터널 종료. Bastion의 직접 SQL handshake와 실제 복제는 정상 | 임시 터널 재연결 및 keepalive 사용. 클라우드 방화벽·라우트 임의 수정 없음 |
| prod 정적 validate에서 alias 오류 | 단독 child-module 검사에는 호출자가 제공하는 alias 문맥이 없음 | prod 루트는 `validate -no-tests`, mock alias가 있는 전체 `terraform test`는 계속 실행 |

SQL 사용자·binlog 보관 시간과 `selectedObjects`/복제 시작은 현재 Terraform provider가 직접 관리하지 않는 운영 단계다. 콘솔의 일회성 수정 대신 저장소의 `replication_poc.py`와 [런북](aws-gcp-replication-poc.md)에 실행·확인 절차를 남겼다. Terraform `No changes`와 별개로 SQL/API 상태를 확인했다.

## 재현과 남은 범위

AWS는 기존 prod S3 state, GCP는 기존 DR GCS state를 사용한다. bootstrap state는 유지했다. 최종 배포에 사용한 private backend/tfvars/비밀번호를 보관하고 다음 apply에도 전달해야 한다. VPN 플래그나 입력을 빼고 적용하면 삭제 계획이 생길 수 있다.

코드 검증은 AWS prod Terraform mock 80개, GCP DR Terraform mock 58개, GCP Python 80개가 통과했다. 양쪽 전체 검증 진입점도 통과했다. GCP 검증에는 별도 정책 테스트 9개, bootstrap mock plan 2개 및 각 plan의 리소스 정책 검사가 포함된다. 독립 리뷰에서 발견한 측정 대상 검증·TLS downgrade·문서 불일치도 보완했다.

이 PoC가 확인한 것은 **사설 DB 연결·초기 적재·CDC**다. 실제 EMR 전체 스키마·데이터·DB 사용자, 파일 동기화, 복제본 승격, 앱 DB 전환, Route 53 수동 failover, GCP에서 발생한 변경의 failback은 별도 리허설이 필요하다. 기존 앱 primary를 검증 replica로 바꾸지 않았으며, 이번에 브라우저 업무 테스트를 다시 수행한 것은 아니다.

VPN·HA 검증 replica는 실제 계정에 남아 있어 비용이 계속 발생한다. 삭제할 때는 Terraform 삭제 방지·복제 중단·DB 사용자 정리를 포함한 별도 계획으로 처리한다
