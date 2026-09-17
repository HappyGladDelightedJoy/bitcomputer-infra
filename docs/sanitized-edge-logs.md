# CloudFront/WAF 요약 로그 전달

`enable_sanitized_edge_logs`는 기본 `false`다. merge만으로 AWS 자원이 생기거나
Datadog 로그 수집이 시작되지 않는다. 활성화 시 기존 CloudFront S3 delivery와 WAF
CloudWatch 로그 그룹을 보존하고, 앞으로 발생하는 로그의 허용 필드 요약만 전달한다.
과거 S3/CloudWatch 로그를 재전송하지 않는다. CloudFront standard logging 지연과
Firehose 버퍼가 있으므로 초 단위 실시간 상태나 무트래픽 시 가용성 증거가 아니다.

## 데이터 계약

| 원본 | Datadog에 전달하는 값 |
| --- | --- |
| CloudFront | event timestamp, HTTP method enum 또는 OTHER, 숫자 status code, duration_ms, 고정 message |
| WAF | event timestamp, HTTP method enum 또는 OTHER, WAF action enum, 선택적 rule type enum·국가 코드, 고정 message |

두 소스 모두 `sanitization: edge-allowlist-v1`을 포함한다. URI/path/query, IP,
인증·쿠키·헤더, user agent/referrer, request/rule ID, matched data, labels와 임의의
중첩 필드는 보내지 않는다. 이 요약으로 환자·개별 요청·API 경로를 추적할 수 없다.
API 경로 및 trace 분석은 별도로 수집되는 backend APM을 사용한다.

Firehose 공통 속성에 `source`, `service`, `sanitization`과 `env`를 명시한다.
`env`는 `common_tags.Environment`에서 가져오므로 prod는 `env:prod`로 전달된다.
AWS 자원의 Environment 태그만으로 Datadog 로그 env가 생긴다고 가정하지 않는다.

CloudFront는 기존 v2 source에 JSON destination을 추가하고 `date`, `time`,
`cs-method`, `sc-status`, `time-taken` 다섯 필드만 요청한다. WAF는 기존 로그 그룹에
구독을 추가한다. 소스마다 별도 Firehose와 source-specific Lambda를 사용하므로
CF JSON/NDJSON과 CloudWatch gzip `DATA_MESSAGE` envelope를 혼동하지 않는다.
CloudWatch `CONTROL_MESSAGE`는 버린다. Firehose built-in decompression은 켜지 않으며
Lambda가 크기를 제한해 해제하고 WAF `logEvents[].message`를 검사한다.

Lambda는 정제된 NDJSON만 `Ok`로 반환한다. 잘못된 데이터·원본/응답 크기 초과는
`ProcessingFailed`이며 원문을 성공 처리하는 분기는 없다. 함수 로그에는 거절 개수만
기록한다. Firehose는 각 Lambda의 qualified version ARN을 사용한다.

`FailedDataOnly` 백업 경로는 기존 로그 버킷의
`firehose/datadog-sanitized-edge/<source>/`다. **변환 실패 객체에는 원문이 포함된다.**
이 경로에 원문 Datadog Forwarder를 붙이거나 백업을 Datadog로 직접 replay하지 않는다.
복구 재전송도 같은 허용 필드 검사를 거쳐야 한다.

## 리소스·권한 범위

- 지역 리소스는 모두 `us-east-1`이며 IAM은 계정 범위다. 로그 Firehose 2개,
  Lambda 2개, 역할 3개와 인라인 정책, 로그 그룹 4개·delivery log stream 4개,
  추가 CF destination/delivery, WAF 구독 1개, 거절 개수 필터 2개, 경보 4개를 만든다.
- 기존 metrics Firehose 2개, CF S3 delivery, WAF logging/redaction 설정과 #76의
  Datadog 역할 AccessDenied 제외 규칙은 유지한다. VPC route/SG/NAT/endpoint를 추가하지 않는다.
- Firehose는 기존 Virginia `datadog-firehose` 시크릿만 읽는다. JSON 형식은
  `{"api_key": "..."}`다. Terraform은 secret version/value를 읽거나 만들지 않으며
  HTTP `access_key`를 state에 넣지 않는다. 기존 AWS 기본 암호화가 전제이며 CMK를
  쓰게 되면 Firehose의 해당 키에 대한 decrypt 권한을 별도 검토해야 한다.
- Firehose 역할은 위 백업 prefix, 자체 delivery 로그, 두 Lambda version, 한 시크릿에만
  접근한다. 버킷 위치/목록 조회는 bucket 범위다. WAF 구독 역할은 해당 stream에만
  PutRecord/PutRecordBatch를 허용하며 trust는 계정·원본 로그 그룹으로 제한한다.
- Lambda 역할은 미리 만든 두 runtime log group에만 로그를 쓴다. 패키지에는 stdlib
  Python 소스 하나만 있으며 SDK, 외부 의존성, 네트워크 호출, secrets/S3/EC2 권한이 없다.
- CF delivery는 `LogDeliveryEnabled=true` 태그를 사용한다. AWS가 공용
  `AWSServiceRoleForLogDelivery`를 생성/재사용하며 이 변경이 그 역할을 소유하지 않는다.
  배포 역할에는 해당 서비스의 CreateServiceLinkedRole, TagDeliveryStream과 새 역할에
  대한 제한된 PassRole 등 리소스 관리 권한이 필요하다.
- `00-bootstrap`은 기존 프로젝트 전체 PassRole 서비스 목록을 늘리지 않는다.
  `${project_name}-prod-edge-log-sanitizer`는 Lambda에만,
  `${project_name}-prod-waf-sanitized-log-subscription`은 CloudWatch Logs에만 전달하도록
  두 별도 statement를 추가한다. 다른 역할이나 dev 역할은 이 추가 권한을 받지 않는다.
- 경보는 HTTP delivery 실패와 sanitizer 거절 개수다. 기존 Virginia SNS topic을
  재사용하며 구독자는 추가하지 않는다. Lambda 오류/timeout, 실제 들어온 건수와
  delivery freshness도 활성화 검증에서 확인한다. missing은 장애로 단정하지 않는다.

## 로컬 검증과 패키징

저장소 루트에서 실행한다. CI의 기존 unittest discovery가 아래 테스트를 포함한다.
Terraform은 저장소에 고정한 1.16.0 및 committed provider lock을 사용한다.
테스트는 AWS mock plan이며 backend·AWS 자격증명은 필요 없다. init은 provider registry
또는 검증된 mirror가 필요하다. Python 테스트는 합성 데이터만 사용한다.

```sh
python scripts/package_edge_log_sanitizer.py --check
python -m unittest discover -s tests -p '*edge_log_sanitizer.py' -v
terraform fmt -check -recursive
terraform -chdir=environments/prod init -backend=false -lockfile=readonly -input=false
terraform -chdir=environments/prod validate
terraform -chdir=environments/prod test -filter=tests/sanitized_edge_logs.tftest.hcl
```

Windows에서 targeted test는 `'-filter=tests\sanitized_edge_logs.tftest.hcl'`로 실행한다.
결과가 반드시 **2 passed**인지 확인한다. 0 tests는 검증 성공이 아니다. 전체 schema/mock
회귀 검사는 `python scripts/validate.py`, Python 회귀 검사는
`python -m unittest discover -s tests -p 'test_*.py'`다. 검증 스크립트는 AWS/TF_VAR 환경을
제거한다. `TF_BINARY`로 pinned CLI를, `TF_CLI_CONFIG_FILE`로 검증된 mirror를 지정할 수 있다.

소스를 수정하면 `python scripts/package_edge_log_sanitizer.py`로 ZIP을 다시 만든다.
도구는 LF newline, 고정 timestamp/권한, 무압축 ZIP을 사용하므로 OS나 zlib 차이로
archive hash가 달라지지 않는다. `--check`는 쓰지 않고 소스와 ZIP 일치를 검사한다.
ZIP과 소스가 다르면 테스트가 실패한다. provider cache, .terraform, credentials는 포함하지 않는다.

## 별도 활성화와 실제 검증

**prod 활성화 전에 bootstrap 권한을 먼저 적용한다.** 권한 있는 운영자가 기존 bootstrap
state와 동일한 입력을 사용해 `00-bootstrap/40-github-actions-permissions.tf`의 변경을
plan·검토·apply한다. CI 역할 자신은 자신의 IAM 정책을 수정할 수 없으며 prod saved-plan은
bootstrap root를 적용하지 않는다. 두 제한된 PassRole grant가 실제 CI 역할 정책에 반영된 뒤
아래 prod 활성화 변경을 진행한다. 이 선행 작업을 생략하면 Lambda 생성 또는 WAF 구독에서
AccessDenied가 발생한다. merge나 로컬 validate는 이 권한 적용을 대신하지 않는다.

1. 현재 main/state를 다시 확인하고 허용 필드, 로그 수집 비용, 계정/리전, 실제 CF v2
   source와 WAF 그룹, 구독 필터 여유(그룹당 최대 2개), 버킷 정책·암호화, SNS 전달처를
   검토한다. CF JSON 필드 template이 위 다섯 필드를 허용하는지도 확인한다.
2. 기존 Virginia secret이 올바른 Datadog AP1 조직의 유효한 API key를 갖는지 운영자가
   확인한다. 값은 출력·commit·Terraform 입력에 넣지 않는다. AP1 ingest/exclusion/index
   규칙과 timestamp 파싱 여부는 실제 synthetic 결과로 검증해야 한다.
3. 별도 활성화 변경으로 `deployment/prod.json`에 `enable_sanitized_edge_logs: true`를
   추가한다. `enable_observability_pipeline: true`와 기존 `edge` 단계가 필요하다.
   CF/WAF 소스가 없으면 모듈 validation이 거부한다. 이 PR은 입력 파일을 변경하지 않는다.
4. [기존 배포 절차](terraform-deployment.md)의 main 수동 `operation=plan`,
   `environment=prod`, `stage=edge`로 정상 production-state plan을 생성한다.
   새 요약 전달 자원만 추가되는지 검토하고 기존 CF S3/WAF/metrics/secret/network의
   교체·삭제가 없는지 확인한다. 검토한 정확한 saved run/attempt와 main SHA로 apply한다.
   로컬 mock 결과를 production plan이나 apply 완료라고 표현하지 않는다.
5. 승인된 apply 후 비임상 synthetic CF 요청과 WAF 테스트를 사용한다. Firehose
   `IncomingRecords`, `DeliveryToHttpEndpoint.Success`/freshness,
   `ExecuteProcessing.Success`, sanitizer rejection, Lambda errors/timeout을 확인한다.
   Datadog에서 `env:prod`와 신규 stream의 `@aws.firehose.arn` 또는 구성된 source/service로 찾고
   CF/WAF 각각 한 결과의 허용 필드와 event timestamp를 확인한다. 요약 속성의 query
   표기는 실제 ingestion 파싱을 확인한 뒤 정한다. ACTIVE 상태만으로 전달 성공이라 하지 않는다.

이 절차는 준비·운영 안내다. 이 변경의 로컬 검증은 live AWS plan, apply, IAM 허용,
실제 envelope, AP1 수신, dashboard 연결 또는 수집 완료를 증명하지 않는다.
Firehose 재시도는 중복을 만들 수 있다. 이 infra 변경은 browser RUM이나 app health/
DB/Redis/MQ/EFS probe, 대시보드 query·ingestion 정책을 자동 구성하지 않는다.

## 중지와 철거

새 WAF 구독과 **추가한** CF sanitized delivery만 먼저 중지하는 유지보수 계획을 검토한다.
기존 S3 delivery나 WAF logging 자체를 끄지 않는다. Firehose buffer가 빠진 뒤
`enable_sanitized_edge_logs=false` 계획을 검토하고 이 opt-in 자원만 철거한다.
기존 CI는 delete/replacement plan을 거부하므로 철거는
[별도 검토한 유지보수 절차](terraform-deployment.md)가 필요하다. 이 제한을 우회하지 않는다.
기존 metrics, SNS, secret, 원본/실패 S3 객체와 AWS 공유 service-linked role은 보존한다.
이미 Datadog에 저장된 요약은 해당 보관 정책을 따르며 Terraform이 지우지 않는다.

## 공식 계약 참고

- [CloudFront v2 logging](https://docs.aws.amazon.com/AmazonCloudFront/latest/DeveloperGuide/standard-logging.html)
- [Datadog Firehose log delivery](https://docs.datadoghq.com/logs/guide/send-aws-services-logs-with-the-datadog-kinesis-firehose-destination/)
- [AWS CDK AP1 logs endpoint](https://github.com/aws/aws-cdk/blob/main/packages/aws-cdk-lib/aws-kinesisfirehose/lib/datadog.ts)
- [Firehose transform failure](https://docs.aws.amazon.com/firehose/latest/dev/data-transformation-failure-handling.html)
- [Firehose secret format](https://docs.aws.amazon.com/firehose/latest/dev/secrets-manager-whats-secret.html)
- [CloudWatch v2 Firehose permissions](https://docs.aws.amazon.com/AmazonCloudWatch/latest/logs/AWS-logs-infrastructure-V2-Firehose.html)
