# 30-data

`feature/terraform-data`의 운영 설정을 기존 SG/KMS 인터페이스와 리소스 이름에 맞춰 이식했다.
상세 정책, import와 배포 인계는 [통합 문서](../../docs/2026-09-06-data-completion.md)를 참고한다.

| 파일 | 책임 |
|---|---|
| 10-rds.tf / 15-service-logs.tf | MySQL 8.4, 관리형 password secret, FILE 로그, 보관 기간·백업/정비 창, 기존 MQ 로그 인수 |
| 20-efs.tf | encrypted elastic EFS, AZ별 mount target, IA/Standard 전환 |
| 30-log-s3.tf / 32-log-delivery-policy.tf | versioned SSE-S3 로그 버킷, 수명주기, ALB/CloudFront v2 쓰기 정책 |
| 35-xray-s3.tf | versioned X-ray S3, IA/이전 버전/미완료 업로드 정리 |
| 40-redis.tf | Redis 7.1, replica/장애 조치, snapshot·정비 창 |
| 50-amazon-mq.tf | RabbitMQ 엔진을 사용하는 private Amazon MQ, TLS 5671, Secrets Manager |
| 60-aws-backup.tf | RDS/EFS 명시 대상과 태그 EBS 선택, 일정, 별도 복원 역할 |
| 70-data-alarms.tf | 선택 RDS CPU/여유 용량 경보, SNS action 입력 |

SG는 RDS 3306, Redis 6379, MQ 5671, EFS 2049별로 `20-security` 출력을 받는다.
Redis는 현재 앱에 맞춰 TLS/IAM 인증을 활성화하지 않는다. data 브랜치의 주석을 실제
IAM 인증 구현으로 취급하지 않는다. 비밀번호 값은 outputs에 노출하지 않는다.

dev/prod 루트는 데이터 설정을 모두 전달한다. 기본 prod 보관 기간은 유지하고,
원본 data의 장기 보관 프로파일은 tfvars로 선택한다. EFS Access Point와 EBS 볼륨은
CSI/PVC가 생성하므로 Terraform이 중복 생성하지 않는다.

기존 RDS 로그는 `existing_rds_log_types`, MQ 생성 이후 로그는 `mq_log_group_name`을
루트에 입력하여 import한다. MQ 로그 보관은 이 인수 단계를 마쳐야 관리된다.
RDS/EFS/MQ/S3/Vault의 prevent_destroy는 dev에도 적용한다.

`Backup=true`는 prod, `Backup=dev`는 dev StorageClass에서 사용한다. 실제 백업 대상과
복원 성공은 AWS 실행 후 확인한다. S3 버킷/IAM만으로 EFS 기반 앱이 S3로 전환되거나
컨테이너 로그가 수집되지는 않는다.
