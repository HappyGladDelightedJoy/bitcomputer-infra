# 30-data

prod root가 호출하는 데이터 계층이다. RDS·ElastiCache·Amazon MQ·EFS에는 `20-security`에서 만든 서로 다른 SG를 연결한다.

| 파일 | 구현 |
|---|---|
| 10-rds.tf | MySQL 8.4, db.t3.medium, Multi-AZ, gp3 20~100GiB, 파라미터 그룹, 7일 자동 백업, 삭제 보호 |
| 20-efs.tf | 암호화 EFS, elastic 처리량, private data subnet별 mount target 3개 |
| 30-log-s3.tf | SSE-S3·public 차단·90일 만료 로그 버킷, 버전 관리 비활성 |
| 35-xray-s3.tf | SSE-S3·public 차단·버전 관리 X-ray 버킷, 비현재 버전 30일 만료 |
| 40-redis.tf | Redis 7.1, cache.t3.medium, 기본 primary 1 + replica 1, 저장 암호화, 7일 snapshot |
| 50-amazon-mq.tf | AWS Amazon MQ의 RabbitMQ 엔진 4.2, mq.m7g.medium, 기본 CLUSTER_MULTI_AZ |
| 60-aws-backup.tf | Backup vault/plan/IAM/selection. RDS·EFS ARN과 Backup=true 태그 선택 선언 |

위 버전과 사이징은 코드 기본값이다. 실제 리전·계정의 지원 조합과 quota는 배포 preflight에서 확인한다.

## 접근과 비밀값

| 서비스 | 입력 SG | 접근 |
|---|---|---|
| RDS | rds_security_group_id | private app CIDR → 3306 |
| Redis | elasticache_security_group_id | private app CIDR → 6379 |
| Amazon MQ | amazonmq_security_group_id | private app CIDR → AMQPS 5671 |
| EFS | efs_security_group_id | private app CIDR → NFS 2049 |

RDS는 AWS가 master password를 관리하고 secret ARN을 출력한다. 스토리지는 `rds_kms_key_arn`으로 암호화하며, master secret에 별도 고객 관리형 키를 지정하지는 않는다. Amazon MQ는 random password를 생성해 username/password/host JSON을 Secrets Manager에 저장한다. MQ password/secret 값은 Terraform state에 들어가므로 state 접근을 제한해야 한다. output은 endpoint와 ARN만 제공한다.

Redis는 현재 앱 계약에 맞춰 `transit_encryption_enabled=false`이며 IAM 인증/RBAC user group을 구성하지 않는다. TLS나 인증 전환은 앱 클라이언트·GitOps 설정과 함께 변경한다. MQ는 관리형 서비스 이름이고 RabbitMQ는 그 서비스에서 사용하는 엔진이다.

## 저장소와 백업

EFS는 여러 노드/AZ의 Pod가 공유할 RWX 저장소다. 이 모듈이 만드는 것은 파일시스템과 mount target이며 Access Point/PV/PVC 생성은 GitOps StorageClass와 CSI 경로를 따른다. mount target 키는 첫 plan에서 확정 가능한 AZ 순서 인덱스다. 기존 Subnet ID 키로 적용한 state는 통합 문서의 migration 설명을 확인한다.

S3 버킷 생성만으로 로그 수집이나 모델·이미지 업로드가 동작하지 않는다. 앱/수집기의 IAM·버킷 정책·실제 producer 설정을 별도로 연결해야 한다. 현재 X-ray S3 규칙은 비현재 버전만 만료시키며, 현재 히트맵 객체를 자동 만료시키는 규칙은 없다.

ArangoDB EBS는 EBS CSI가 PVC에 따라 동적으로 만든다. GitOps StorageClass의 `Backup=true` 태그와 Backup selection을 맞추고 실제 볼륨이 백업 대상에 들어오는지 확인한다. snapshot 존재와 애플리케이션 복원 성공은 별도 검증이다.

전체 입력은 variables.tf, 출력은 outputs.tf를 따른다. prod root는 SG 4개·subnet IDs·KMS ARN을 연결하고 나머지 사이징은 모듈 기본값을 사용한다. dev에 별도 사이징을 적용하려면 dev root부터 연결해야 한다.
