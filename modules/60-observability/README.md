# 60-observability

AWS 지표와 로그 필터 숫자를 Datadog AP1 으로 보내는 AWS 쪽 부품을 만든다.
로그 원문은 기존 AWS 저장소에 두고 Datadog 으로 보내지 않는다. 별도 opt-in으로
CloudFront/WAF의 허용 필드 요약만 추가 전달할 수 있다. Datadog 콘솔 설정
(AWS 통합 등록, 대시보드, 모니터)은 이 모듈이 하지 않는다.

## 만드는 것

```text
Metric Stream       서울 1개 · us-east-1 1개, OpenTelemetry 1.0
Firehose            리전마다 1개, Datadog metrics AP1 HTTP endpoint, 실패분만 로그 버킷 firehose/
Log metric filter   EMR/Logs 네임스페이스, 차원 없음. 파운데이션 9개 · 클러스터 단계 3개
Query definition    RDS error · MQ · VPC Flow REJECT · CloudTrail AccessDenied · EKS audit 403
Secrets Manager     이름으로 읽기만 한다(철거해도 남는다). datadog · observability-db · 리전별 datadog-firehose
SNS · 경보          토픽도 이름으로 읽기만 한다(철거해도 남는다). 경보: Firehose 전달 성공·신선도, CloudTrail AccessDenied, EKS audit 403
IAM                 Firehose 역할 · Metric Stream 역할 · Datadog 통합 역할(External ID 가 있을 때, 읽기 전용 정책 + primary 경보 토픽에만 sns:Publish 하는 별도 정책)
```

## 적용 조건

| 입력 | 기본값 | 켜는 시점 |
|---|---|---|
| enable_observability_pipeline | false | Datadog API 키를 넣을 준비가 됐을 때 |
| enable_cluster_log_filters | false | 루트가 `enable_observability_pipeline && enable_karpenter` 로 넘긴다 |
| enable_sanitized_edge_logs | false | edge 단계에서 기존 CF/WAF 소스·키·허용 필드·비용을 검토한 뒤 별도 활성화 |
| datadog_external_id | "" | Datadog AWS 통합 페이지에서 External ID 를 받은 뒤 |

EKS 컨트롤 플레인 로그 그룹 `/aws/eks/<cluster>/cluster` 는 eksctl 이 만든다. 그 그룹에
붙는 필터는 클러스터 단계에서만 만들고, 그룹이 없으면 plan 이 data source 에서 멈춘다.
클러스터를 철거하기 전에 단계 플래그를 먼저 내린다.

플래그를 켠 뒤 손으로 할 일:

```bash
# 값은 셸 기록에 남지 않게 파일로 넘기고 바로 지운다.
aws secretsmanager put-secret-value --region ap-northeast-2 \
  --secret-id emr-platform/prod/datadog-firehose --secret-string file://api-key.json
aws secretsmanager put-secret-value --region us-east-1 \
  --secret-id emr-platform/prod/datadog-firehose --secret-string file://api-key.json
aws secretsmanager put-secret-value --region ap-northeast-2 \
  --secret-id emr-platform/prod/datadog --secret-string file://api-key.json
```

`api-key.json` 형식은 `{"api_key": "..."}` 이다(Firehose 가 정한 키 이름).
`emr-platform/prod/observability-db` 는 `{"username": "...", "password": "..."}` 이다.
값이 들어가기 전의 Firehose 전달은 실패하고 전달 성공 경보가 울린다.

## 로그 버킷

Firehose 는 30-data 로그 버킷의 `firehose/datadog-metrics/<region>/` 에 전달 실패분만
쓴다. 버킷 정책은 바꾸지 않는다. 같은 계정 역할이라 IAM 정책만으로 쓸 수 있고,
버킷 정책에는 Deny 가 없으며 암호화는 SSE-S3 다. 버킷 정책에 Deny 를 더할 때는
`<name_prefix>-datadog-firehose` 역할을 빼야 한다. us-east-1 Firehose 도 서울 버킷에
쓴다. 수명주기(30일 IA · 90일 만료)가 그대로 적용된다.

## 로그 메트릭 필터

| 키 | 지표 | 로그 그룹 | 단계 |
|---|---|---|---|
| cloudtrail-access-denied | CloudTrailAccessDenied | CloudTrail | 파운데이션 |
| cloudtrail-network-security-change | CloudTrailNetworkSecurityChange | CloudTrail | 파운데이션 |
| cloudtrail-iam-write | CloudTrailIamWrite | CloudTrail | 파운데이션 |
| ssm-session-start | SsmSessionStart | CloudTrail | 파운데이션 |
| vpc-flow-reject | VpcFlowReject | VPC Flow Logs(기본 형식) | 파운데이션 |
| rds-error | RdsErrorLogErrors | RDS error | 파운데이션 |
| rds-slowquery | RdsSlowQueries | RDS slowquery | 파운데이션 |
| mq-general-warn-error | MqGeneralWarnError | MQ general | 파운데이션 |
| redis-slowlog | RedisSlowLogEntries | Redis slow-log | 파운데이션 |
| eks-audit-forbidden | EksAuditForbidden | EKS cluster | 클러스터 |
| eks-secret-get | EksSecretGet | EKS cluster | 클러스터 |
| eks-authenticator-failure | EksAuthenticatorFailure | EKS cluster | 클러스터 |

`log_group_names` 에 이름이 없는 항목은 만들지 않는다. authenticator 와 MQ 패턴은 실제
로그로 확인하기 전까지 임시값이다. 켠 뒤 실제 줄로 확인한다.

```bash
aws logs test-metric-filter --filter-pattern '"access denied"' \
  --log-event-messages '<authenticator 로그 한 줄>'
```

cloudtrail-access-denied 는 Datadog 통합 역할(10-datadog-integration.tf)의 세션이 낸
AccessDenied 를 뺀다. 그 역할이 일부러 안 준 권한을 매분 정찰하며 내는 거부라 경보를
계속 울리기 때문이다.

## 파일 구성

```text
00-data.tf                  계정·리전 조회와 리전별 전달 묶음
10-datadog-integration.tf   Datadog AP1 통합 역할(읽기 전용)
12-datadog-notify.tf        Datadog 모니터가 경보 SNS 토픽에 발행하는 권한(쓰기 전용, primary 토픽만)
20-log-metric-filters.tf    EMR/Logs 메트릭 필터
25-metric-streams.tf        Metric Stream · Firehose · 두 IAM 역할 · 전달 오류 로그
27-sanitized-edge-logs.tf   선택적 CF/WAF 요약 로그 전달 · Lambda 허용 필드 변환
assets/edge_log_sanitizer.* 검토할 Lambda 소스와 결정적으로 생성한 배포 ZIP
30-log-queries.tf           Logs Insights 저장 쿼리
40-secrets.tf               값 없는 시크릿 틀
50-delivery-alarms.tf       SNS 토픽과 경보
variables.tf                모듈 입력
outputs.tf                  모듈 출력
versions.tf                 Terraform 및 Provider 요구사항
```

us-east-1 자원은 provider 별칭 대신 리소스의 `region` 인자로 만든다(40-platform 의
CloudFront 로그 전달과 같은 방식). 호출하는 쪽에서 providers 를 넘기지 않는다.

## 모듈 출력

```text
alarm_topic_arn
alarm_topic_arns
datadog_integration_role_arn
datadog_secret_name
observability_db_secret_name
firehose_secret_arns
metric_stream_names
log_metric_names
```

비활성 상태에서는 `log_metric_names` 만 빈 목록이고 나머지는 null 이다. 루트 출력으로
옮길 때는 null 인 것만 옮긴다 - 빈 목록·빈 맵 출력은 plan 에 출력 변경을 만든다.

## 철거와 재구축

시크릿과 경보 SNS 토픽(+이메일 구독)은 이 모듈이 만드는 것이 아니라 이름으로 읽기만
하는 데이터소스다(`40-secrets.tf`, `50-delivery-alarms.tf`, `ac0f402`). 철거는 이
자원들을 지우지 않고 `terraform state rm` 만 한다 - 값을 손으로 넣는 시크릿을 구축마다
다시 만들면 키를 매번 새로 넣어야 했고, 토픽 구독은 메일로 사람이 확인해야 해서
재구축마다 다시 받기 번거로웠기 때문이다. 자세한 목록과 재구축 절차는 루트
[README 의 "남기는 것"](../../README.md#남기는-것)을 따른다.

빈 계정에서 이 이름의 시크릿·토픽이 하나도 없는 **최초 구축**이면
`enable_observability_pipeline` 을 켜기 전에 사람이 먼저 만든다 - 루트 README 의
["빈 계정에서 시작할 때"](../../README.md#빈-계정에서-시작할-때)에 정확한 명령이 있다.

## 선택적 CloudFront/WAF 요약 로그

`enable_sanitized_edge_logs`는 기본 false이며 기존 metrics Firehose 두 개와 분리된다.
켜면 us-east-1에 로그용 Firehose 두 개와 필수 Lambda 변환을 만들고 AP1 로그 intake로
요약만 전송한다. CF의 기존 S3 delivery, WAF의 기존 CloudWatch 보관·redaction,
네트워크 경로, 기존 시크릿 값은 바꾸지 않는다. 변환 실패 백업에는 원문이 들어갈 수 있으므로
`firehose/datadog-sanitized-edge/`를 원문 Forwarder에 연결하면 안 된다.

[허용 필드·검증·활성화·철거 절차](../../docs/sanitized-edge-logs.md)를 따른다.
prod 활성화 전에 운영자가 `00-bootstrap`의 두 역할 전용 PassRole 권한을 먼저 적용한다.
로그 `env`는 `common_tags.Environment`에서 명시적으로 전달한다(prod는 `env:prod`).
merge는 수집 활성화가 아니며, 로컬 mock 테스트는 실제 AWS 전달·Datadog 수신을 증명하지 않는다.
