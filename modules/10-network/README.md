# 10-network

## 만드는 것

```text
VPC                       prod 10.0.0.0/16 · dev 10.1.0.0/16
Private App Subnet x3     EKS Node와 Private ALB
Private Data Subnet x3    RDS · ElastiCache · AmazonMQ · EFS Mount Target
IGW                       CloudFront VPC Origin 조건을 위해 VPC에 부착
Private App Route Table   App Subnet 3개가 공동 사용
Private Data Route Table  Data Subnet 3개가 공동 사용
```

Public Subnet과 NAT Gateway를 만들지 않는다. 모든 Subnet에서 Public IPv4 자동
할당을 비활성화한다.

## 인터넷 경로

Private Route Table에 `0.0.0.0/0` 기본 경로를 만들지 않는다.

IGW는 CloudFront VPC Origin의 필수 조건이므로 VPC에 부착하지만 Private Route
Table에는 연결하지 않는다. 따라서 Private Subnet의 외부 인터넷 통신에는 사용되지
않는다.

AWS 서비스 연결은 `15-vpc-endpoints` 모듈이 담당한다. GitHub처럼 VPC Endpoint를
제공하지 않는 외부 서비스의 통신은 별도의 Egress 구조 없이는 사용할 수 없다.

## 서브넷 태그

```text
Private App  kubernetes.io/role/internal-elb        = 1
Private App  kubernetes.io/cluster/<cluster_name>    = shared
Private App  karpenter.sh/discovery                  = <cluster_name>
```

`eksctl`은 기존 Subnet에 이 태그를 추가하지 않는다. 태그가 없으면 AWS Load
Balancer Controller가 Private ALB를 생성할 Subnet을 찾지 못할 수 있으므로
Terraform에서 미리 설정한다.

`kubernetes.io/cluster/<cluster_name>`은 `eksctl`이 새 Subnet을 만들지 않고
기존 Subnet을 클러스터에 받아들일 때(`vpc.subnets`로 기존 ID를 지정하는 방식)
요구하는 태그다. 값은 `shared`로 둔다 — Terraform이 Subnet을 소유하고 EKS는
공유해서 쓴다는 의미다.

`karpenter.sh/discovery`는 Karpenter의 `EC2NodeClass`가 `subnetSelectorTerms`로
Subnet을 찾을 때 보는 태그다. 값은 클러스터 이름과 같아야 Karpenter가 만드는
`securityGroupSelectorTerms`와 짝이 맞는다. 두 태그 모두 `cluster_name` 변수값을
그대로 쓰므로 `eksctl` 클러스터 이름과 반드시 일치해야 한다.