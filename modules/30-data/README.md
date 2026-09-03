# 30-data

## 만드는 것

| 파일 | 자원 |
|---|---|
| `10-rds.tf` | RDS MySQL, 서브넷 그룹, 파라미터 그룹 |
| `20-efs.tf` | EFS, 마운트 타깃 x3, 액세스 포인트 |
| `30-log-s3.tf` | 로그 수집용 S3 |
| `35-xray-s3.tf` | X-ray 산출물 S3 |
| `40-redis.tf` | ElastiCache |
| `50-amazon-mq.tf` | AmazonMQ (RabbitMQ) |
| `60-aws-backup.tf` | AWS Backup 계획과 selection |

## RDS

```
엔진      MySQL          버전은 로컬 compose 와 맞춘다
인스턴스   db.t3.medium
스토리지   gp3 20GiB, 오토스케일 상한 100GiB
Multi-AZ  활성화
DB 이름   bitcomputer    적재 스크립트가 이 이름을 본다
백업      7일, 삭제 보호, 최종 스냅샷 생성
암호화     고객 관리형 KMS, 자동 회전
로그      error · slowquery 를 CloudWatch 로
비밀번호   manage_master_user_password = true.  Secrets Manager 가 만든다
```

**평문 비밀번호를 코드나 tfvars 에 넣지 않는다.** 애플리케이션은 External Secrets
Operator 로 받는다.

## S3 를 둘 두는 이유

담는 것이 다르다.

```
로그용     컨테이너 로그 · CloudFront · WAF · ALB 액세스 로그
X-ray용    CheXpert 사례 산출물 + 질의 히트맵 + SQUID 가중치
```

**질의 히트맵은 추론 한 번에 파일 하나씩 무한히 쌓인다.** 라이프사이클로 자동
만료시킬 수 있다는 것이 EFS 대신 S3 를 쓸 실질 근거다.

## EFS 인 이유

**ReadWriteMany 가 필요하다.** 같은 디렉터리를 Spring 이 `original/` 에,
flask-radiology 가 `overlay/` 에 각자 쓴다. EBS 는 ReadWriteOnce 라 안 된다.

`RADIOLOGY_ENGINE=xray` 인 지금은 flask 가 호출되지 않아 Spring 혼자 쓰지만,
**flask 를 켜는 순간 조용히 깨진다.**

용량은 작다(X-ray 원본 1장 46KB). 단가가 S3 의 10배여도 이 규모에서 절대 금액
차이가 무의미하다.

## Redis (ElastiCache)

```
엔진        Redis 7.1
노드        cache.t3.medium
포트        6379 (평문)
복제        redis_replicas 만큼. 0이면 단일 노드
스냅샷      7일 보존
```

**`transit_encryption_enabled = false`로 둔다.** 앱이 지금 평문 6379로 접속하는
구조라, 켜면 애플리케이션 커넥션 문자열과 클라이언트 TLS 설정을 같이 바꿔야
한다. 이번 범위에는 넣지 않았다(design doc 4절 "이번에 하지 않는 것").

`redis_replicas = 0`이면 `multi_az_enabled`·`automatic_failover_enabled`도
같이 끈다 — Replica가 없는데 장애 조치 옵션만 켜 두면 대상이 없어 오류가 난다.

## AmazonMQ

```
엔진        RabbitMQ 4.2
배포        Cluster (노드 3개 x 3 AZ)
인스턴스     mq.m7g.medium x3
포트        AMQP 5671 (TLS)
```

**`mq.t3.micro` 는 선택지가 아니다.** 신규 생성이 막혔고 지원 종료가 2026-10-01
이며 클러스터도 지원하지 않는다. RabbitMQ 4.2 는 `mq.m7g` 에서만 된다.

**streams 를 만들지 않는다.** AmazonMQ 가 지원하지 않아 데이터 손실이 된다. 우리는
일반 큐만 쓴다.

**컨슈머 예산을 유지한다.** `VALIDATION_JOB_BUDGET_SECONDS=110` 은 RabbitMQ
하트비트 주기 두 배(120초)보다 작아야 한다 — 넘기면 브로커가 연결을 닫고 같은
비싼 작업이 무한 재처리된다.

## AWS Backup

**볼륨 ID 를 Terraform 이 모른다.** ArangoDB 의 EBS 는 PVC 가 동적으로 만든다.
**태그로 선택한다.**

```
StorageClass   tagSpecification 으로 볼륨에 태그를 붙인다   (gitops 레포)
AWS Backup     그 태그를 selection 조건으로 쓴다             (여기)
```

**둘이 어긋나면 백업 계획은 만들어지는데 대상이 0건이 된다.** 콘솔에서 초록으로
보이므로 복원할 때까지 모른다.

EBS 스냅샷은 crash-consistent 다. ArangoDB 는 WAL 이 있어 대부분 복구되지만
**복원을 한 번은 실제로 해 봐야 한다.**

무엇이 복구되고 무엇이 안 되는지 갈라 둔다.

| | 복구 경로 |
|---|---|
| 처방 그래프 원본 | 엑셀 → ETL 재적재 (4.5분) |
| 합성 케이스 | 스크립트 재실행 (결정론적) |
| X-ray 코퍼스 | CheXpert 재시드 (4.5분) |
| **운영 중 쌓인 피드백 이력** | **백업뿐이다** |

## 입력 / 출력

```text
입력   name_prefix · common_tags · vpc_id · private_data_subnet_ids · data_sg_id
       rds_kms_key_arn (모두 20-security 출력)
       rds_instance_class · rds_engine_version · rds_multi_az · rds_backup_retention_days
       rds_deletion_protection · redis_node_type · redis_engine_version · redis_replicas
       mq_instance_type · mq_engine_version · mq_deployment_mode · mq_username
       efs_transition_to_ia · backup_retention_days
       (기본값은 전부 prod 목표값. dev나 다른 사이징이 필요하면 override)

출력   rds_address · rds_port · rds_master_user_secret_arn
       redis_primary_endpoint · redis_port
       mq_amqps_endpoint(host만, 포트 5671은 별도) · mq_secret_arn
       efs_id · xray_bucket · logs_bucket · backup_vault_name
```
