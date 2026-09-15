# 20-security

Data 및 Platform에서 사용할 보안 기반을 만든다.

## 만드는 것

```text
Security Group   RDS · ElastiCache · Amazon MQ · EFS · Bastion
IAM              Bastion Role · Instance Profile
KMS              RDS 및 Master User Secret용 고객 관리형 Key · Alias
EKS 접근         조건부 Bastion Access Entry · View Policy · API 접근 규칙
WAF              조건부 CloudFront용 Web ACL
```

VPC Endpoint Security Group은 `15-vpc-endpoints`에서 관리한다.
Terraform 실행 권한 기반은 `00-bootstrap`에서 관리한다.

ACM 인증서는 전달받은 domain_name이 비어 있지 않을 때 us-east-1에서 요청한다.
prod에 기존 acm_certificate_arn이 지정돼 있으면 새 인증서를 요청하지 않는다.

DNS 검증 레코드는 자동 등록하지 않는다. acm_validation_records 출력을 이용해
DNS에 등록하고, 인증서가 ISSUED 상태인지 확인한 뒤 CloudFront를 활성화한다.

CloudFront 사용자 지정 도메인을 사용할 경우 준비된 인증서 ARN을
prod의 `acm_certificate_arn`으로 전달한다.

## 파일 구성

```text
10-data-security-groups.tf   Data 서비스 전용 SG 및 접근 규칙
20-bastion-security.tf       Bastion SG 및 egress
25-bastion-eks-access.tf     조건부 Bastion EKS 접근
30-bastion-iam.tf            Bastion Role · Instance Profile
40-rds-kms.tf                RDS KMS Key · Alias
40-waf.tf                    조건부 CloudFront WAF
50-acm.tf                   조건부 CloudFront 인증서 요청
variables.tf                모듈 입력
outputs.tf                  모듈 출력
versions.tf                 Terraform 및 Provider 요구사항
```

## 데이터 서비스 SG

EKS 생성 전에도 구성할 수 있도록 Private App Subnet CIDR을 접근 소스로 사용한다.

| 대상 | Ingress Source | 프로토콜/포트 |
|---|---|---|
| RDS MySQL | Private App Subnet CIDR | TCP 3306 |
| ElastiCache Redis | Private App Subnet CIDR | TCP 6379 |
| Amazon MQ RabbitMQ | Private App Subnet CIDR | TCP 5671 |
| EFS | Private App Subnet CIDR | TCP 2049 |

RabbitMQ 관리 콘솔 포트는 열지 않는다.

Data SG에는 별도 egress rule을 만들지 않는다.
허용된 요청에 대한 응답 트래픽은 Security Group의 Stateful 동작으로 처리된다.

## Bastion SG

Bastion은 Private App Subnet에 배치하며 Public IP를 할당하지 않는다.
Bastion SG에 ingress rule을 만들지 않고 SSM Session Manager로 접속한다.

```bash
aws ssm start-session \
  --region ap-northeast-2 \
  --target <bastion-instance-id>
```

Bastion egress는 다음 용도로 제한한다.

| Destination | 프로토콜/포트 | 목적 |
|---|---|---|
| VPC Endpoint SG | TCP 443 | Interface Endpoint 접근 |
| S3 Managed Prefix List | TCP 443 | S3 네트워크 접근 |
| Private App Subnet CIDR | TCP 443 | EKS Private API 접근 |
| VPC DNS Resolver | UDP/TCP 53 | DNS 조회 |
| RDS SG | TCP 3306 | 데이터 서비스 점검 |
| ElastiCache SG | TCP 6379 | 데이터 서비스 점검 |
| Amazon MQ SG | TCP 5671 | 데이터 서비스 점검 |

네트워크 접근 허용과 IAM 권한은 별개다.
S3 경로가 열려 있어도 객체 다운로드에는 해당 객체를 읽을 IAM 권한이 필요하다.

Bastion에서 EFS나 RabbitMQ 관리 콘솔에 직접 접근하는 규칙은 만들지 않는다.

## Bastion IAM

EKS는 별도 실행 환경에서 eksctl로 생성한다.
Bastion에는 인프라 생성 권한을 부여하지 않는다.

Bastion Role의 신뢰 주체는 EC2이며 다음 권한을 제공한다.

- `AmazonSSMManagedInstanceCore`
- 지정한 EKS Cluster에 대한 `eks:DescribeCluster`
- `emr/*` Private ECR Repository 읽기
- ECR 인증 토큰 조회

다음 권한은 제공하지 않는다.

- Terraform 및 CloudFormation 실행을 위한 인프라 관리 권한
- IAM 변경 및 `iam:PassRole`
- EC2 생성·삭제
- ECR Push 및 Repository 변경
- 광범위한 S3 접근

Bastion 세션에서 Instance Profile 자격 증명을 사용하는 경우 이 Role의 권한이
적용된다.

Session Manager 세션 로그 쓰기 권한은 이 모듈이 붙이지 않는다. `40-platform`의
`enable_session_logging`이 켜지면 인라인 정책 `<name_prefix>-bastion-session-logs`를
이 Role에 붙인다. 쓰기 액션(`logs:CreateLogStream` · `logs:PutLogEvents` ·
`logs:DescribeLogStreams`)은 세션 로그 그룹 하나로 한정하고, 그룹을 찾는
`logs:DescribeLogGroups`만 `*` 대상이다. `logs:CreateLogGroup`은 주지 않는다.
이 모듈은 Role 이름을 `bastion_role_name`으로 내보낼 뿐이다.

## Bastion EKS 접근

`enable_bastion_cluster_access`의 기본값은 `false`다.

EKS 생성 후 활성화하면 다음을 구성한다.

- 기존 EKS Cluster 정보 조회
- Cluster SG에 Bastion SG로부터 TCP 443 ingress 허용
- Bastion Role의 EKS Access Entry
- 클러스터 범위의 `AmazonEKSClusterAdminPolicy` 연결(gitops bootstrap 을 kubectl apply 하려면 쓰기 권한이 필요)

이는 읽기 접근을 위한 구성이다.
Cluster Admin이나 Helm 설치 권한을 제공하지 않는다.
모든 Kubernetes 리소스에 대한 조회 권한을 보장하는 것도 아니다.

이미 적용한 값을 `false`로 변경하면 해당 접근 리소스의 삭제가 계획될 수 있다.
변경 전 plan을 확인한다.

## RDS KMS

RDS 저장 데이터와 RDS가 관리하는 Master User Secret 암호화에 사용할
고객 관리형 KMS Key를 만든다.

```text
Alias                alias/<name_prefix>-rds
Key rotation         활성화
Deletion window      30일
Terraform lifecycle  prevent_destroy
```

암호화된 Secret을 읽는 주체에는 Secrets Manager 권한과 함께 필요한 KMS 권한도
별도로 검토해야 한다.

## CloudFront WAF

`enable_cloudfront_waf`의 기본값은 `false`다.
prod에서는 `enable_cloudfront` 값을 전달한다.

활성화 시 `aws.us_east_1` Provider로 `CLOUDFRONT` 스코프 Web ACL을 생성한다.
CloudFront 연결은 `40-platform`의 Distribution에서 `web_acl_id`로 처리한다.

이 모듈은 ALB에 WAF를 연결하지 않는다.

## 모듈 입력

```text
name_prefix
common_tags
vpc_id
vpc_cidr
private_app_subnet_cidrs
vpc_endpoint_security_group_id
eks_cluster_name
enable_bastion_cluster_access
enable_cloudfront_waf
enable_waf_logging
waf_log_retention_days
domain_name
```

prod의 기본 EKS Cluster 이름은 `emr-platform-prod`다. eksctl/cluster-prod.yaml의
metadata.name과 같아야 한다.

호출하는 루트 모듈에서 기본 AWS Provider와 `aws.us_east_1` 별칭을 전달한다.

## 모듈 출력

```text
rds_security_group_id
elasticache_security_group_id
amazonmq_security_group_id
efs_security_group_id
bastion_security_group_id
bastion_role_arn
bastion_role_name
bastion_instance_profile_name
rds_kms_key_id
rds_kms_key_arn
rds_kms_alias_name
waf_web_acl_arn
acm_certificate_arn
acm_validation_records
waf_log_group_name
```

WAF가 비활성화돼 있으면 `waf_web_acl_arn`은 null이다.

## 검증 기준

- 기존 Network 및 Endpoint에 의도하지 않은 변경이 없어야 한다.
- Bastion SG에 ingress rule이 없어야 한다.
- Data SG는 지정한 소스와 서비스 포트만 허용해야 한다.
- Bastion에는 인프라 생성·변경 권한이 없어야 한다.
- KMS 자동 회전과 삭제 보호 구성을 확인한다.
- EKS 접근 활성화 시 대상 Cluster와 Role이 정확해야 한다.
- WAF 활성화 시 Provider와 Scope가 정확해야 한다.

## WAF 로그

`70-waf-logging.tf`는 us-east-1 CloudWatch 로그 그룹과 WAF 로그 전달을 연결한다.
`enable_waf_logging`의 기본값은 `true`이며 WAF가 활성화된 경우에만 만들어진다.
보관 기간은 `waf_log_retention_days`(기본 30일)를 따르고 Authorization 헤더,
Cookie 헤더, query string을 가린다. 이는 로그 redaction이며 WAF sampled request
설정과는 별개다.

Cookie 헤더를 통째로 가리므로 `access_token` 쿠키도 남지 않는다. 반면
`X-XSRF-TOKEN` 헤더와 URI 경로는 가리지 않아 로그에 남는다. 보관 30일은 로그 보관
기준(14~30일) 안이다. 가림 필드를 더 늘리는 변경은 운영 중인 로그 설정을 바꾸므로
플래그 뒤에서만 한다.

Bastion의 도구 S3 객체 읽기 정책은 버킷을 소유한 `40-platform`에서 해당 Role에
연결한다.
