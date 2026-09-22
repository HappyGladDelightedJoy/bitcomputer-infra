# AWS RDS → GCP Cloud SQL 복제 PoC

기존 앱용 DB를 보존하고 합성 데이터베이스 `emrreplicationpoc`만 별도 외부 복제본에 적재합니다. 이 검증은 VPN·초기 적재·CDC 확인이며, 앱 전체 데이터 이전·파일 동기화·DNS 전환·승격·failback 완료를 의미하지 않습니다.

## 리소스 소유권

| 구성 | 소유 코드/state |
|---|---|
| AWS VGW·CGW 2개·VPN 연결 2개/터널 4개 | `modules/25-vpn`, 기존 AWS prod S3 state |
| RDS PSA 접근 규칙·반환 경로·ROW binlog | AWS security/network/data, 같은 prod state |
| GCP HA gateway·Router·4개 터널/BGP·PSA 경로 교환 | `gcp/modules/25-vpn`, 기존 GCP DR GCS state |
| 기존 primary와 분리된 HA 검증 복제본·source·root | `gcp/environments/dr/32-replication-validation.tf`, 같은 DR state |
| RDS SQL 사용자·binlog 보관·합성 표 | `scripts/replication_poc.py prepare` (DB 운영 작업) |
| provider가 지원하지 않는 selectedObjects·검증·복제 시작 | 같은 스크립트의 `scope`, `verify`, `start` |

영구 state 구분은 bootstrap/DR 그대로입니다. 검증 복제본은 `replication_validation_source=null`인 기본 구성에서는 생성되지 않습니다. 기존 앱 handoff는 이 복제본을 가리키지 않습니다.

## 순서

1. AWS profile의 `sts get-caller-identity`, GCP project/ADC, 양쪽 기존 backend를 확인합니다. 새 state로 기존 리소스를 재생성하지 않습니다.
2. 기존 입력을 보존합니다. 이전 자동 zone 선택으로 만들어진 SQL/Redis는 `sql_primary_zone`, `redis_primary_zone`에 실제 zone을 넣습니다. ZONAL/BASIC을 이번 연결 검증 때문에 HA로 바꾸지 않습니다. `prevent_destroy`를 우회하지 않습니다.
3. GCP `vpn_enabled=true`, `aws_cidrs=[AWS VPC CIDR]`로 gateway/router를 먼저 만듭니다. 아직 peer/tunnels는 비어 있습니다.
4. AWS prod에 `enable_gcp_vpn=true`, GCP gateway의 `gcp_vpn_interfaces`, `gcp_router_asn`, `gcp_replication_cidrs=[PSA CIDR]`, 터널별 `gcp_vpn_shared_secrets`를 넣습니다. 검토한 plan 파일만 apply합니다.
5. AWS `terraform output -json gcp_vpn_handoff`의 `peer_interfaces`와 `tunnels`를 GCP 입력에 전달합니다. 같은 PSK를 GCP `shared_secrets`에 전달합니다. source private IP는 RDS DNS에서 확인하며, CA는 현재 RDS CA에 맞춥니다.
6. SSM으로 RDS에 localhost 터널을 엽니다. 아래 private config와 비밀번호 JSON을 로컬에 만들고 `prepare`를 실행합니다. `PyMySQL`이 필요합니다. SQL은 SSM 소켓을 사용해도 RDS hostname과 공식 CA를 검증합니다.
7. GCP `replication_validation_source`(host, username, database_version, ca_certificate), `replication_validation_password`, `replication_validation_observer_password`를 설정합니다. source와 새 HA 복제본을 생성합니다. 기존 SQL/Redis/Filestore 삭제·교체가 포함된 plan은 적용하지 않습니다.
8. 양쪽 터널/BGP UP, GCP에서 AWS prefix 학습, PSA로 반환하는 AWS data route를 확인합니다. Cloud SQL이 RDS로 연결하므로 RDS의 source는 GKE Pod CIDR이 아닌 PSA CIDR입니다.
9. `scope` → `verify` → `start`를 실행합니다. `scope`는 비어 있는 검증 대상에서만 합성 DB 범위를 설정하고 API GET으로 확인합니다. 검증 오류가 있으면 `start`를 실행하지 않습니다. 실행 중인 복제본을 덮어쓰거나 오류를 건너뛰지 않습니다.
10. IAP로 Bastion SSH에 접속한 뒤 `-L 127.0.0.1:23306:REPLICA_PRIVATE_IP:3306` 터널을 엽니다. `REPLICA_PRIVATE_IP`는 생성된 검증 복제본의 실제 private IP입니다. 앱 primary를 사용하지 않습니다. MySQL은 터널 안에서도 TLS로 연결하며, SQL Admin API에서 확인한 해당 인스턴스 전용 CA만 신뢰합니다. 공유 CA 모드와 TLS 미지원 서버는 거부합니다. 별도 Pod나 외부 Service는 필요 없습니다.
11. `measure`는 초기 10행, INSERT/UPDATE/DELETE 30회, 최종 내용 일치를 확인합니다. 매 조회는 autocommit으로 새 스냅샷을 읽습니다. 표의 시간은 같은 클라이언트에서 RDS commit 응답을 받은 뒤 GCP에서 처음 관측하기까지이며, 100ms 폴링·접속 지연이 포함됩니다. 지속 운영 RPO 보장값은 아닙니다.
12. 양쪽 Terraform plan과 source scope/복제 상태를 다시 확인합니다. provider 미지원 SQL 운영 상태는 Terraform `No changes`만으로 검증되지 않으므로 별도로 확인합니다. 임시 터널은 종료합니다. 복제본/터널 리소스의 보존·제거는 별도 plan으로 관리합니다.

## 명령과 private config

```sh
python gcp/scripts/replication_poc.py prepare --config PRIVATE/poc-config.json --output prepare.json
python gcp/scripts/replication_poc.py scope   --config PRIVATE/poc-config.json --output scope.json
python gcp/scripts/replication_poc.py verify  --config PRIVATE/poc-config.json --output verify.json
python gcp/scripts/replication_poc.py start   --config PRIVATE/poc-config.json --output start.json
python gcp/scripts/replication_poc.py measure --config PRIVATE/poc-config.json --output measure.json
```

config 필드: `aws_account_id`, `aws_profile`, `aws_region`, `rds_instance`, `rds_endpoint`, `source_uuid`(SQL로 확인), `source_host`(RDS private IPv4), `source_tunnel_port`, `replica_tunnel_port`, `rds_ca_file`, `replication_username`(`emr_gcp_` 접두사), `psa_cidr`, `binlog_retention_hours`(24~168), `gcp_project_id`, `source_name`, `replica_name`, `password_file`.

비밀번호 파일 필드: `replication_password`(16~32자), `observer_password`(16자 이상). 둘은 Terraform에 입력한 값과 같아야 합니다. 로컬 config/비밀번호/tfvars/plan JSON/state는 Git에 올리지 않습니다. 최종 apply에 사용한 입력과 backend를 보관하고 이후 apply에도 반드시 같은 입력을 전달합니다.

`prepare`·`scope`·`start`·`measure`는 dry-run 없이 실제 실행합니다. `measure`도 합성 테이블에 INSERT/UPDATE/DELETE를 수행합니다. 초기 적재가 끝나기 전에는 테스트 DB에 추가 쓰기를 하지 않습니다. 실제 업무 DB로 확대할 때는 RDS 초기 덤프의 쓰기 중지 구간과 앱 계정·파일 동기화를 별도 설계해야 합니다.

## PoC 중 반영한 제약

- Cloud SQL source 비밀번호는 최대 32자입니다. Terraform과 SQL 준비 스크립트가 이 조건을 검사합니다.
- replica 생성 요청에는 `maintenance_window`를 보내지 않습니다. primary의 기존 유지보수 시간은 유지합니다.
- 이미 만들어진 ZONAL SQL/BASIC Redis의 실제 zone이 Bastion zone과 다를 수 있습니다. 실제 zone을 override로 보존해야 불필요한 이전·교체를 막을 수 있습니다.
- AWS prod의 aliased child-module mock 검사는 `terraform test`로 실행합니다. `scripts/validate.py`는 prod 루트 정적 검증에 `-no-tests`를 사용한 뒤 모든 mock test를 실행하므로 테스트를 생략하지 않습니다.

RDS HA failover로 IP가 달라지면 source representation의 host도 다시 확인해야 합니다. 현재 Terraform resource는 host/자격 증명 변경을 교체로 처리할 수 있으며 `prevent_destroy`가 막습니다. 보호 장치를 지우거나 콘솔에서만 고치지 말고 source 변경·복제 재연결 절차를 검토합니다. DB 복제는 Redis 세션이나 EFS/GCS 파일까지 동기화하지 않습니다.

## 근거

- [GCP HA VPN ↔ AWS: 두 VPN 연결/네 터널, IKEv2 transform 제한](https://docs.cloud.google.com/network-connectivity/docs/vpn/how-to/connect-ha-vpn-aws-peer-gateway)
- [Cloud SQL 외부 복제본·사용자·초기 적재 준비](https://docs.cloud.google.com/sql/docs/mysql/replication/configure-replication-from-external)
- [관리형 초기 적재, selectedObjects, 검증/시작](https://docs.cloud.google.com/sql/docs/mysql/replication/managed-import-replication-from-external)
- [RDS binlog 보관 시간 프로시저](https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/mysql-stored-proc-configuring.html)
