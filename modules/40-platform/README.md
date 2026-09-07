# 40-platform

Private Bastion과 조건부 CloudFront 구성을 관리한다.
ALB 자체는 생성하지 않는다.

## 파일 구성

```text
10-bastion.tf                Bastion EC2 및 Instance Profile 연결
20-cloudfront.tf             조건부 CloudFront Distribution · VPC Origin
21-cloudfront-alb-access.tf  선택적 CloudFront → ALB 접근 규칙
30-waf-association.tf        WAF 연결 방식 설명. 리소스 없음
50-bastion-tools.tf          Bastion 도구 번들 버킷 · SSM 설치 문서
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
bastion_role_arn
bastion_tools_bundle
enable_access_logs
logs_bucket_arn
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
bastion_tools_bucket
bastion_tools_document
cloudfront_log_delivery_id
```

CloudFront가 비활성화돼 있으면 관련 출력은 null이다.

## 검증 및 삭제 주의사항

Terraform validate 성공은 실제 Origin 연결이나 애플리케이션 동작까지
검증한 결과가 아니다.

CloudFront 활성화 후에는 Origin 접근, Target 상태, Viewer 요청 및 WAF 동작을
별도로 확인한다.

삭제할 때는 CloudFront와 VPC Origin의 의존성을 해소한 뒤 ALB를 정리한다.
컨트롤러 소유 ALB를 Terraform에서 별도로 생성하거나 중복 관리하지 않는다.

## Bastion 도구 번들

NAT가 없어 Bastion이 인터넷에서 직접 도구를 받을 수 없다.
`50-bastion-tools.tf`는 도구 번들 전용 S3 버킷과 SSM 설치 문서를 만든다.

`bastion_tools_bundle=null`이면 버킷과 문서만 만들고 설치는 하지 않는다.
Linux x86_64 tar.gz를 `bastion/` 아래에 올린 뒤 그 key와 SHA-256을 넣으면
SSM Association이 다운로드·해시 검증 후 kubectl·Helm·eksctl·AWS CLI를 설치한다.

버킷에 대한 읽기 권한은 `bastion_role_arn`으로 받은 Bastion Role에 이 모듈에서
직접 붙인다. 버킷을 소유한 쪽이 정책을 관리한다.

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
