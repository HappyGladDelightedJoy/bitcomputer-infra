# 10-network

## 만드는 것

```text
VPC                       prod 10.0.0.0/16 · dev 10.1.0.0/16
Private App Subnet x3     EKS Node와 Private ALB
Private Data Subnet x3    RDS · ElastiCache · AmazonMQ · EFS Mount Target
IGW                       CloudFront VPC Origin 조건을 위해 VPC에 부착
Private App Route Table   App Subnet 3개가 공동 사용
Private Data Route Table  Data Subnet 3개가 공동 사용
Flow Log (선택)           REJECT만 CloudWatch Logs로 · enable_flow_logs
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
Private App  kubernetes.io/role/internal-elb = 1
Private App  kubernetes.io/cluster/<eks_cluster_name> = shared
Private App  karpenter.sh/discovery = <eks_cluster_name>
```

`eksctl`은 기존 Subnet에 이 태그를 추가하지 않는다. 태그가 없으면 AWS Load
Balancer Controller가 Private ALB를 생성할 Subnet을 찾지 못할 수 있으므로
Terraform에서 미리 설정한다.

`eks_cluster_name`은 prod root의 `cluster_name`에서 전달된다. EKS·GitOps의 클러스터 이름과 일치시킨다.

## Flow Logs

`enable_flow_logs=true`일 때만 만든다(기본 false). prod root는 이 값에
`enable_observability_pipeline`을 넘기고 보관 일수는 넘기지 않는다.

```text
대상         VPC 전체의 거부(REJECT) 흐름만
로그 그룹    /aws/vpc/<name_prefix>/flow-logs-reject
보관         14일 · flow_log_retention_days
형식         기본 v2 14필드. log_format을 지정하지 않는다
집계 간격    10분 · max_aggregation_interval = 600
전달 역할    <name_prefix>-vpc-flow-logs
```

- ACCEPT까지 받으면 VPC Endpoint·데이터 서비스 트래픽이 전부 쌓여 로그량에 비해
  얻는 정보가 적다. SG·NACL에 막힌 흐름만 남긴다.
- 형식을 바꾸지 않는 것은 `60-observability`의 거부 건수 지표 필터가 v2 필드 순서를
  전제하기 때문이다. 기록할 흐름이 없거나(NODATA) 건너뛴(SKIPDATA) 레코드는 action이
  `-`라 필터에 걸리지 않는다.
- 전달 역할은 `aws:SourceAccount`(이 계정)와 `aws:SourceArn`(이 리전의
  `vpc-flow-log/*`) 조건을 만족할 때만 맡을 수 있다. 쓰기 권한은 이 로그 그룹으로
  좁힌다.
- 출력 `flow_log_group_name`(비활성 시 null)은 `60-observability`가 거부 건수 지표
  필터를 걸 로그 그룹으로 쓴다.
- 한 번 켠 뒤 false로 되돌리면 Flow Log·로그 그룹·역할의 삭제가 계획되어 CI의
  `review_actions`가 plan을 거부한다. 끄는 것은 따로 검토한 철거 절차로 한다.
