# 40-platform

Private Bastion과 조건부 CloudFront 구성을 관리한다.
ALB 자체는 생성하지 않는다.

## 파일 구성

```text
10-bastion.tf                Bastion EC2 및 Instance Profile 연결
15-bastion-session-logs.tf   조건부 Session Manager 세션 로그 · 기본 설정 문서 · Bastion 쓰기 정책
20-cloudfront.tf             조건부 CloudFront Distribution · VPC Origin
21-cloudfront-alb-access.tf  선택적 CloudFront → ALB 접근 규칙
30-waf-association.tf        WAF 연결 방식 설명. 리소스 없음
60-access-logs.tf            조건부 CloudFront v2 Access Log 전달
variables.tf                모듈 입력
outputs.tf                  모듈 출력
versions.tf                 Terraform 및 Provider 요구사항
```

## 두 단계로 구성

```text
Network · VPC Endpoint · Security
→ Bastion 생성
→ 별도 EKS 및 Kubernetes 구성
→ 컨트롤러가 Private ALB 생성
→ CloudFront 활성화
```

초기에는 `enable_cloudfront=false`로 Bastion을 생성한다.
Private ALB가 준비된 뒤 CloudFront를 활성화한다.

Terraform은 ALB를 조회해 VPC Origin으로 사용한다.
ALB·Listener·Target Group의 생성과 관리는 Kubernetes 컨트롤러가 담당한다.

## Bastion

```text
AMI             Amazon Linux 2023 x86_64 최신 AMI를 SSM Parameter로 조회
Instance Type   t3.medium
Root Volume     gp3 20GiB · 암호화
Subnet          전달받은 Private App Subnet
Public IP       없음
접속 방식        SSM Session Manager
IMDS            IMDSv2 강제
```

prod에서는 Private App Subnet 목록의 첫 번째 Subnet을 전달한다.

Bastion SG와 Instance Profile은 `20-security`에서 생성한다.
Bastion SG에는 ingress rule을 만들지 않는다.

User Data는 SSM Agent를 활성화하고 시작한다.
kubectl·Helm·eksctl 등의 운영 도구는 자동 설치하지 않는다.

최신 AMI를 조회하므로 이후 AMI 변경에 따라 Instance 교체가 계획될 수 있다.
적용 전 plan에서 교체 여부를 확인한다.

## Bastion 접속 및 도구

```bash
aws ssm start-session \
  --region ap-northeast-2 \
  --target <bastion-instance-id>
```

접속하는 실행 환경에는 AWS CLI와 Session Manager Plugin이 필요하다.

NAT가 없으므로 외부 바이너리를 Bastion에서 직접 다운로드하는 것을 전제로
하지 않는다. 필요한 경우 인터넷이 가능한 환경에서 바이너리와 체크섬을 검증하고,
승인된 S3 경로를 통해 전달한다.

S3를 통한 전달에는 네트워크 경로뿐 아니라 필요한 객체 읽기 권한도 있어야 한다.
설치 경로에 따라 관리자 권한도 필요하다.

Bastion의 EKS 읽기 접근은 `20-security`에서 별도로 관리한다.
이 모듈은 Kubernetes 운영 권한을 추가하지 않는다.

## CloudFront

```text
Origin             기존 Private ALB를 사용하는 VPC Origin
Origin Protocol    HTTP
Viewer             HTTP 요청을 HTTPS로 리다이렉트
Cache Policy       CachingDisabled
Origin Request     AllViewer
WAF                Security 모듈의 Web ACL ARN을 web_acl_id로 연결
```

프론트와 API를 같은 Viewer 도메인으로 제공하는 구성을 전제로 한다.
실제 라우팅과 앱 동작은 별도 배포 단계에서 검증한다.

CloudFront 생성 전에는 다음을 준비한다.

- 사용 가능한 Private Application Load Balancer
- ALB Listener와 정상적인 Target
- VPC Origin에 필요한 VPC 및 네트워크 조건
- CloudFront에서 ALB로 접근할 Security Group 규칙
- 연결할 WAF Web ACL ARN

## ALB 접근 규칙의 관리 주체

`manage_alb_ingress`의 기본값은 `false`다.

`enable_cloudfront=true`이면서 `manage_alb_ingress=true`이면 Terraform이
지정한 ALB SG에 다음 접근 규칙을 생성한다.

```text
Source    CloudFront origin-facing Managed Prefix List
Protocol  TCP
Port      80
```

이때 `alb_security_group_id`는 대상 ALB에 연결된 SG여야 한다.

`manage_alb_ingress=false`이면 필요한 접근 규칙을 외부에서 준비한다.
이 값을 false로 두는 것만으로 ALB 접근이 자동 허용되지는 않는다.

같은 규칙을 Terraform과 Kubernetes 컨트롤러가 중복 관리하지 않도록
관리 주체를 먼저 결정한다.

## 인증서

기본 CloudFront 도메인을 사용하는 경우:

```hcl
domain_name         = ""
acm_certificate_arn = null
```

사용자 지정 도메인을 사용하는 경우에는 해당 도메인을 포함하는
발급 완료된 us-east-1 ACM 인증서 ARN을 전달한다.

이 모듈은 전달받은 인증서 ARN을 사용한다.
prod는 기존 acm_certificate_arn을 우선 사용하며, 지정하지 않은 경우
20-security에서 요청한 인증서 ARN을 전달한다.

Terraform으로 인증서를 요청할 때는 enable_cloudfront=false를 유지한다.
DNS 검증을 완료하고 인증서가 ISSUED 상태인지 확인한 뒤 CloudFront를 활성화한다.
DNS 검증 레코드와 사용자 지정 도메인 DNS 연결은 별도로 관리한다.

## 주요 CloudFront 입력

```text
enable_cloudfront
alb_arn
waf_web_acl_arn
manage_alb_ingress
alb_security_group_id
domain_name
acm_certificate_arn
bastion_ami_id
enable_access_logs
logs_bucket_arn
enable_session_logging
session_log_retention_days
bastion_role_name
```

prod에서는 `enable_cloudfront`를 Security 모듈에도 전달해 WAF 생성을 제어한다.

이미 생성한 CloudFront를 비활성화하거나 ALB 관리 플래그를 변경하면
관련 리소스 삭제가 계획될 수 있으므로 plan을 검토한다.

## 출력

```text
bastion_instance_id
bastion_private_ip
bastion_availability_zone
cloudfront_domain_name
cloudfront_distribution_id
cloudfront_vpc_origin_id
cloudfront_log_delivery_id
session_log_group_name
session_log_group_arn
```

CloudFront가 비활성화돼 있으면 관련 출력은 null이다.
세션 로그가 비활성화돼 있으면 `session_log_group_name`·`session_log_group_arn`은 null이다.

## 검증 및 삭제 주의사항

Terraform validate 성공은 실제 Origin 연결이나 애플리케이션 동작까지
검증한 결과가 아니다.

CloudFront 활성화 후에는 Origin 접근, Target 상태, Viewer 요청 및 WAF 동작을
별도로 확인한다.

삭제할 때는 CloudFront와 VPC Origin의 의존성을 해소한 뒤 ALB를 정리한다.
컨트롤러 소유 ALB를 Terraform에서 별도로 생성하거나 중복 관리하지 않는다.

## Bastion AMI

NAT가 없어 Bastion이 인터넷에서 직접 도구를 받을 수 없다. 도구(kubectl · Helm ·
eksctl · AWS CLI)는 `00-bootstrap`의 Image Builder 파이프라인이 AMI에 구워 둔다.
이 모듈은 `bastion_ami_id`로 받은 그 AMI로 Bastion을 띄울 뿐이다.

plan 단계에서 AMI가 이 계정 소유이고(`owners = ["self"]`), `available` 상태이며,
Bastion 파이프라인이 붙인 `Role=bastion` 태그가 있는지 확인한다. 셋 중 하나라도
아니면 plan이 실패한다.

최신 AL2023을 따라가지 않는 이유: AMI가 갱신될 때마다 Bastion 교체 계획이 나와
삭제를 막는 CI apply가 멈췄다. 새 AMI로 바꾸는 것은 사람이 ID를 바꿀 때만 일어난다.
굽는 방법은 `00-bootstrap/README.md`의 "Bastion AMI"를 본다.

Bastion의 EKS 접근(access entry·Cluster SG ingress)은 이 모듈이 아니라
`20-security`의 `enable_bastion_cluster_access`가 담당한다.

## CloudFront Access Log

`enable_access_logs`의 기본값은 `false`다.

활성화하면 CloudFront v2 로그 API(us-east-1)로 Delivery Source·Destination·
Delivery를 만들어 `logs_bucket_arn`이 가리키는 S3 버킷에 JSON으로 전달한다.
버킷 정책은 `30-data`가 만들며, 정책이 적용된 뒤의 ARN을 전달해야 한다.
legacy ACL 기반 로깅은 사용하지 않는다.

인증 쿠키와 query string은 수집 필드에서 제외한다.
ALB Access Log 설정은 GitOps 소유이며 이 모듈에서 다루지 않는다.

## Session Manager 세션 로그

`enable_session_logging`의 기본값은 `false`다. prod 루트는
`enable_observability_pipeline`을 넘기고, 켤 때는 `20-security`의
`bastion_role_name`을 함께 넘겨야 한다(비어 있으면 plan이 실패한다).

```text
로그 그룹       /aws/ssm/<name_prefix>/sessions · 30일(session_log_retention_days)
기본 설정 문서  SSM-SessionManagerRunShell (Session · JSON) · 계정·리전 공용
전달 방식       CloudWatch 스트리밍 켬 · S3 사용 안 함 · 유휴 종료 20분
쓰기 권한       Bastion Role 인라인 정책 <name_prefix>-bastion-session-logs
                Karpenter 노드 Role 인라인 정책 <name_prefix>-karpenter-node-session-logs (45-karpenter)
```

SSM Agent가 Bastion 인스턴스 역할로 `logs` Interface Endpoint를 거쳐 쓴다. 쓰기
액션은 세션 로그 그룹 하나로 한정하고 `logs:CreateLogGroup`은 주지 않는다. 그룹은
Terraform이 만든다. Bastion 인스턴스와 User Data는 바뀌지 않는다.

기본 설정 문서는 계정·리전 공용이라 Bastion이 아닌 인스턴스로 여는 세션에도 적용된다.
그 인스턴스 역할에 쓰기 권한이 없으면 SSM Agent는 경고만 남기고 기록 없이 세션을 연다.
세션은 실패하지 않으므로 알아차리기 어렵다. 그래서 prod 루트는 같은 플래그로
`45-karpenter`에 `session_log_group_arn` 출력을 넘기고, Karpenter 노드 역할에도 같은
쓰기 권한을 붙인다.

덮지 못하는 인스턴스가 남는다. eksctl이 만드는 `system` 관리형 노드그룹의 역할은
Terraform 밖에 있어 이 정책이 붙지 않는다. 그런데 eksctl은 노드 역할에 기본으로
`AmazonSSMManagedInstanceCore`를 붙이므로 이 노드도 세션 대상이다. 여기로 연 세션은
CloudWatch로 스트리밍되지 않는다. 같은 계정·리전의 dev 인스턴스도 마찬가지다.

그래서 운영자 IAM의 `ssm:StartSession` 대상은 Bastion 인스턴스 ARN으로 좁히기를 권한다.
노드에서 할 작업도 Bastion 세션 안에서 하면 그 화면 출력이 Bastion 세션으로 기록된다.
대상을 좁히지 못했다면 CloudTrail `StartSession` 이벤트의 `requestParameters.target`이
Bastion 인스턴스인지 주기적으로 확인한다.

`cloudWatchEncryptionEnabled`는 `false`로 둔다. `true`는 KMS로 암호화한 로그 그룹을
요구하는데 이 그룹은 기본 암호화라, 켜면 세션이 시작되지 않는다.

기본 설정 문서는 계정·리전에 하나뿐이고 dev와 prod가 같은 계정·리전을 쓴다. 그래서
prod 루트만 켜고 dev 루트는 켜지 않는다. 콘솔에서 Session Manager 기본 설정을 한 번이라도
저장했다면 문서가 이미 있다. 켜기 전에 확인하고, 있으면 루트의
`import_session_manager_preferences=true`를 켜는 PR에 함께 넣어 인수한다.

```bash
aws ssm describe-document \
  --region ap-northeast-2 \
  --name SSM-SessionManagerRunShell
```

세션 화면 출력이 그대로 기록된다. Bastion에서 DB나 API를 조회하면 그 결과(환자 정보
포함)도 남으므로 이 로그 그룹을 읽을 수 있는 주체(`logs:GetLogEvents` ·
`logs:FilterLogEvents` · `logs:StartQuery`)를 좁게 유지한다.

누가 언제 세션을 열었는지(`StartSession`)는 이 그룹이 아니라 `30-data`의 CloudTrail
로그 그룹 `/aws/cloudtrail/<name_prefix>-management`에 남는다.

켠 뒤 `false`로 되돌리면 문서 삭제가 계획되고, 문서가 삭제되면 같은 계정·리전의
Session Manager 기본 설정(dev 포함)이 초기화된다. 삭제가 계획되므로 CI의
`review_actions`가 plan을 거부한다. 끄는 것은 따로 검토한 철거 절차로 한다.
