# 10-network

## 만드는 것

```text
VPC                     prod 10.0.0.0/16 · dev 10.1.0.0/16
private app 서브넷 x3     EKS 노드와 Private ALB
private data 서브넷 x3    RDS · ElastiCache · AmazonMQ · EFS 마운트 타깃
IGW                     CloudFront VPC Origin 조건을 위해 VPC에 부착만 함
라우팅 테이블             인터넷 기본 경로 없음
VPC 엔드포인트            AWS 서비스에 Private 연결
Endpoint SG             Interface Endpoint 전용
```

Public Subnet과 NAT Gateway를 만들지 않는다. 공인 IP를 가진 리소스도 만들지
않는다.

## 인터넷 경로

Private Route Table에 `0.0.0.0/0` 기본 경로를 만들지 않는다.

IGW는 CloudFront VPC Origin의 필수 조건이므로 VPC에 부착하지만, Private
Route Table에는 연결하지 않는다. 따라서 Private Subnet의 외부 인터넷 통신에는
사용되지 않는다.

GitHub와 외부 LLM API처럼 VPC Endpoint를 제공하지 않는 서비스의 통신은 이
모듈에서 구성하지 않는다. 별도의 Egress Proxy 또는 중계 구조를 결정한 후
추가한다.

## VPC 엔드포인트

```text
S3                       Gateway
ssm                      Interface
ssmmessages              Interface
ec2messages              Interface
ec2                      Interface
ecr.api                  Interface
ecr.dkr                  Interface
sts                      Interface
eks                      Interface
oidc-eks                 Interface
elasticloadbalancing     Interface
autoscaling              Interface
logs                     Interface
secretsmanager           Interface
cloudformation           Interface
```

S3 Gateway Endpoint는 Private App 및 Data Route Table에 연결한다.

Interface Endpoint는 Private App Subnet에 생성하고 Private DNS를 활성화한다.
Endpoint 전용 Security Group은 Private App Subnet CIDR에서 들어오는 HTTPS
443 통신만 허용한다.

NAT가 없으므로 EKS Node와 Pod가 사용할 컨테이너 이미지는 Private ECR에
저장해야 한다. ECR 이미지 Layer를 내려받기 위해 S3 Gateway Endpoint도 함께
필요하다.

Interface Endpoint는 시간당 비용이 발생하므로 실제 사용하는 AWS 서비스만
단계적으로 추가한다.

## 서브넷 태그

```text
private app  kubernetes.io/role/internal-elb = 1
```

`eksctl`은 기존 Subnet에 이 태그를 추가하지 않는다. 태그가 없으면 AWS Load
Balancer Controller가 Private ALB를 생성할 Subnet을 찾지 못할 수 있으므로
Terraform에서 미리 설정한다.
