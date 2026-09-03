# 20-security

후속 Data 및 Platform 모듈이 사용할 최소 보안 기반을 만든다.

## 만드는 것

```text
Security Group   RDS · ElastiCache · AmazonMQ · EFS · Bastion · Internal ALB
IAM              Bastion Role · Instance Profile
KMS              RDS 전용 고객 관리형 키와 Alias
```

VPC Endpoint Security Group은 `15-vpc-endpoints`, GitHub Actions IAM Role은
`00-bootstrap`에서 관리한다.

ACM과 WAF는 이번 모듈에서 만들지 않는다.

- CloudFront Viewer 인증서와 WAF는 `us-east-1`에서 생성한다.
- CloudFront와 ALB 사이를 HTTPS로 전환할 경우 ALB 인증서는
  `ap-northeast-2`에서 생성한다.

## 파일 구성

```text
10-data-security-groups.tf   RDS · ElastiCache · AmazonMQ · EFS
20-bastion-security.tf       Bastion SG
30-alb-security.tf           Internal ALB SG
40-bastion-iam.tf            Bastion Role · Instance Profile
50-rds-kms.tf                RDS KMS Key · Alias
variables.tf
outputs.tf
versions.tf
```

## SG 순환 참조를 피한다

EKS Cluster Security Group은 `eksctl`이 나중에 만든다. Terraform에서 Cluster SG
ID를 미리 참조하면 구축 순서가 꼬이므로 EKS Node와 Pod의 데이터 서비스 접근은
Private App Subnet CIDR을 소스로 사용한다.

Bastion과 데이터 Security Group은 같은 Terraform 모듈에서 생성하므로 Bastion
egress는 대상 데이터 SG를 직접 참조한다.

모든 Security Group은 기본 egress를 제거하고 별도 ingress/egress rule 리소스로
필요한 통신만 허용한다.

## 데이터 서비스 SG

| 대상 | Ingress Source | 프로토콜/포트 |
|---|---|---|
| RDS MySQL | Private App Subnet CIDR | TCP 3306 |
| ElastiCache Redis | Private App Subnet CIDR | TCP 6379 |
| AmazonMQ RabbitMQ | Private App Subnet CIDR | TCP 5671 |
| EFS | Private App Subnet CIDR | TCP 2049 |

RabbitMQ 관리 콘솔 포트는 열지 않는다.

데이터 서비스 SG에는 별도 egress rule을 만들지 않는다. 허용된 요청에 대한 응답
트래픽은 Security Group의 Stateful 동작으로 처리된다.

## Bastion SG

Bastion은 Private App Subnet에 배치하며 Public IP를 할당하지 않는다.

인바운드 규칙은 없다. 접속은 SSM Session Manager만 사용한다.

VS Code나 SSH 포트포워드가 필요하면 다음처럼 SSM을 사용한다.

```bash
aws ssm start-session \
  --target <instance-id> \
  --document-name AWS-StartPortForwardingSession \
  --parameters 'portNumber=22,localPortNumber=2222'
```

Bastion egress:

| Destination | 프로토콜/포트 | 목적 |
|---|---|---|
| VPC Endpoint SG | TCP 443 | SSM · ECR · EKS 등 Interface Endpoint |
| S3 Managed Prefix List | TCP 443 | 패키지 및 ECR Image Layer |
| Private App Subnet CIDR | TCP 443 | EKS Private API Endpoint |
| VPC DNS Resolver | UDP/TCP 53 | Private DNS |
| RDS SG | TCP 3306 | 운영 점검 |
| ElastiCache SG | TCP 6379 | 운영 점검 |
| AmazonMQ SG | TCP 5671 | 운영 점검 |

Bastion에서 EFS로 직접 접근하거나 RabbitMQ 관리 콘솔에 접근하는 규칙은 만들지
않는다.

## Internal ALB SG

초기 CloudFront VPC Origin과 Internal ALB 사이는 HTTP 80을 사용한다.

Ingress:

```text
CloudFront Managed Prefix List → TCP 80
```

사용할 AWS Managed Prefix List:

```text
com.amazonaws.global.cloudfront.origin-facing
```

Egress:

| Target | 프로토콜/포트 |
|---|---|
| frontend | TCP 3000 |
| spring-boot | TCP 8080 |
| xraygraph | TCP 8000 |

Egress 대상은 Private App Subnet CIDR로 제한한다.

CloudFront VPC Origin이 생성되면 AWS가 다음 이름의 Service-managed SG를 자동으로
생성한다.

```text
CloudFront-VPCOrigins-Service-SG
```

Service-managed SG를 이용하는 방식은 CloudFront Managed Prefix List보다 더
좁지만 VPC Origin 생성 후에만 사용할 수 있다. AWS 예약 이름으로 시작하는 SG를
Terraform에서 직접 만들지 않는다.

Custom Domain과 서울 리전 ALB 인증서가 준비되면 CloudFront와 ALB 사이를 HTTPS
443으로 전환한다.

## CloudFront VPC Origin NACL 주의사항

CloudFront VPC Origin 트래픽은 NACL 인바운드 규칙을 평가하지 않지만, 응답 경로의
NACL 아웃바운드 규칙은 평가한다.

따라서 별도 Custom NACL을 적용할 경우 CloudFront로 돌아가는 다음 Ephemeral Port를
허용해야 한다.

```text
TCP 1024-65535
```

현재 기본 NACL을 사용한다면 별도 변경은 필요하지 않다.

## Bastion IAM

EKS Cluster는 Bastion이 아니라 GitHub Actions에서 생성한다.

Bastion IAM Role은 EC2만 Assume할 수 있으며 다음 권한만 가진다.

- `AmazonSSMManagedInstanceCore`
- `emr-platform-prod-eks`에 대한 `eks:DescribeCluster`
- `emr/*` Private ECR Repository 읽기
- ECR 인증 토큰 조회

Bastion에는 다음 권한을 부여하지 않는다.

- Terraform 및 CloudFormation 실행 권한
- IAM 변경과 `iam:PassRole`
- EC2 생성·삭제
- ECR Push 및 Repository 변경
- 광범위한 S3 접근

Bastion에 접속한 사용자는 Instance Profile 권한을 사용한다. Kubernetes API 권한은
EKS 생성 후 Access Entry와 RBAC에서 별도로 연결한다.

## RDS KMS

RDS 및 RDS가 관리하는 Master User Secret 암호화에 사용할 고객 관리형 KMS Key를
만든다.

```text
Alias                alias/emr-platform-prod-rds
Key rotation         활성화
Deletion window      30일
Terraform lifecycle  prevent_destroy
```

## 모듈 입력

```text
name_prefix
common_tags
vpc_id
vpc_cidr
private_app_subnet_cidrs
vpc_endpoint_security_group_id
eks_cluster_name
```

Production EKS Cluster 이름은 다음으로 고정한다.

```text
emr-platform-prod-eks
```

## 모듈 출력

```text
rds_security_group_id
elasticache_security_group_id
amazonmq_security_group_id
efs_security_group_id
bastion_security_group_id
alb_security_group_id
bastion_role_arn
bastion_instance_profile_name
rds_kms_key_id
rds_kms_key_arn
rds_kms_alias_name
```

## 구축 후 검증

- 기존 Network 및 VPC Endpoint 자원이 변경되거나 삭제되지 않아야 한다.
- Public ingress가 없어야 한다.
- Bastion ingress가 없어야 한다.
- ALB ingress는 CloudFront Managed Prefix List의 TCP 80만 허용해야 한다.
- ALB egress는 TCP 3000, 8000, 8080만 허용해야 한다.
- 데이터 SG는 정의된 서비스 포트만 허용해야 한다.
- Bastion에는 인프라 생성 권한이 없어야 한다.
- KMS Key는 자동 회전과 `prevent_destroy`가 설정돼야 한다.
