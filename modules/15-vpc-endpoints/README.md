# 15-vpc-endpoints

NAT Gateway가 없는 Private VPC에서 EKS, Karpenter, Bastion 및 애플리케이션이
AWS 서비스에 접근할 수 있도록 VPC Endpoint를 생성한다.

## 만드는 것

```text
Endpoint Security Group   Private App Subnet CIDR의 HTTPS 443만 허용
S3 Gateway Endpoint       App/Data Route Table에 연결
Interface Endpoint x14    Private App Subnet 3개에 Endpoint ENI 생성
```

## Endpoint 목록

```text
s3                       Gateway
bedrock-runtime           Interface
ec2                       Interface
ec2messages               Interface
ecr.api                   Interface
ecr.dkr                   Interface
eks                       Interface
elasticfilesystem         Interface
elasticloadbalancing      Interface
logs                      Interface
secretsmanager            Interface
sqs                       Interface
ssm                       Interface
ssmmessages               Interface
sts                       Interface
```

S3 Gateway Endpoint는 ECR Image Layer와 Bastion의 AL2023 패키지 및 도구 파일에
사용한다.

Interface Endpoint는 Private DNS를 활성화한다. ECR Image Manifest와 인증은
`ecr.api`, Registry 통신은 `ecr.dkr`, 실제 Image Layer 다운로드는 S3 Gateway
Endpoint를 사용한다.

Karpenter는 `ec2`, `eks`, `ssm`, `sqs`, `sts`를 사용한다. Cluster Autoscaler를
사용하지 않으므로 `autoscaling` Endpoint는 만들지 않는다.

SSM 세션은 `ssmmessages`(명령·데이터 채널)와 `ec2messages`(에이전트 상태·설정
채널)를 함께 쓴다. 이전에는 최신 SSM Agent가 `ssmmessages`만으로 충분하다고
보고 `ec2messages`를 뺐지만, 두 API는 역할이 달라 하나만 있으면 Agent 등록이나
세션 유지 단계에서 실패할 수 있다. 안전하게 둘 다 만든다.

`logs`는 CloudWatch Logs 전용이다. Fluent Bit가 컨테이너 로그를 보내는 경로이자
RDS·AmazonMQ의 `enabled_cloudwatch_logs_exports`/`logs` 설정이 실제로 로그를
전달하는 경로이기도 하다.

`elasticfilesystem`은 EFS CSI 컨트롤러가 마운트 타깃과 액세스 포인트 정보를
조회할 때, `eks`는 Bastion에서 `aws eks update-kubeconfig`를 실행할 때 쓴다.

`bedrock-mantle`은 현재 ap-northeast-2에서 VPC Endpoint Service를 제공하지 않아
생성하지 않는다. 향후 지원 리전으로 변경할 때 추가한다.

Interface Endpoint는 Endpoint와 AZ 단위로 시간당 비용이 발생한다. 현재 구성은
14개 서비스를 3개 AZ에 배치하므로 Endpoint ENI 42개가 생성된다.