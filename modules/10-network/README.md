# 10-network

## 만드는 것

```
VPC                    prod 10.0.0.0/16 · dev 10.1.0.0/16
private app 서브넷 x3    EKS 노드와 ALB
private data 서브넷 x3   RDS · ElastiCache · AmazonMQ · EFS 마운트 타깃
IGW                    VPC 에 부착만. 라우팅 테이블에 넣지 않는다
Regional NAT           1개, Automatic Mode
라우팅 테이블
VPC 엔드포인트
```

**public 서브넷을 만들지 않는다.** ALB 는 CloudFront VPC Origin 이 닿는 private
이고, Bastion 은 SSM 전용이다. 공인 IP 를 가진 자원이 하나도 없다.

## Regional NAT

```hcl
resource "aws_nat_gateway" "regional" {
  vpc_id            = aws_vpc.main.id
  availability_mode = "regional"
}
```

Automatic Mode 에서는 `subnet_id`, `allocation_id`, `availability_zone_address` 를
지정하지 않는다. 세 AZ 의 라우팅 테이블이 **같은 NAT ID** 를 기본 경로로 쓴다.

**대가 둘.** 스케일 다운·재확장 때 egress IP 가 바뀌고, 확장에 최대 60분이 걸리며
그동안 교차 AZ 트래픽이 생길 수 있다. 지금 밖으로 나가는 곳은 상류 LLM API 와
GHCR 뿐이고 둘 다 허용목록이 없어 문제가 없다. 외부가 우리 IP 를 허용목록에 넣어야
하는 요구가 생기면 Manual Mode 로 EIP 를 고정한다.

## VPC 엔드포인트

```
S3          Gateway.  private app / data 라우팅 테이블에 연결
ssm         Interface
ssmmessages Interface
ec2messages Interface
```

**Bastion 이 private 에 있어 SSM 접속에 세 엔드포인트가 다 필요하다.** Regional NAT
으로도 되지만 엔드포인트가 더 좁고 안정적이다. Interface 엔드포인트는 시간당 비용이
있으므로 필요한 것만 만든다.

**ECR 엔드포인트는 만들지 않는다.** 레지스트리가 GHCR 이라 어차피 NAT 를 탄다.

## 서브넷 태그

```
private app  kubernetes.io/role/internal-elb = 1
```

**여기서 붙인다.** `eksctl` 은 기존 서브넷에 태그를 추가하지 않는다. 없으면 LB
컨트롤러가 서브넷을 못 찾고, 클러스터를 다 만든 뒤 Gateway 가 안 뜨는 형태로
드러난다.
