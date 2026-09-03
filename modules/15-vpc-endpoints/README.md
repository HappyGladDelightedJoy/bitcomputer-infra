# 15-vpc-endpoints

NAT Gateway가 없는 Private VPC에서 EKS, Karpenter, Bastion 및 애플리케이션이
AWS 서비스에 접근할 수 있도록 VPC Endpoint를 생성한다.

## 만드는 것

```text
Endpoint Security Group   Private App Subnet CIDR의 HTTPS 443만 허용
S3 Gateway Endpoint       App/Data Route Table에 연결
Interface Endpoint x12    Private App Subnet 3개에 Endpoint ENI 생성
```

## Endpoint 목록

```text
s3                       Gateway
bedrock-runtime           Interface
ec2                       Interface
ecr.api                   Interface
ecr.dkr                   Interface
eks                       Interface
elasticfilesystem         Interface
elasticloadbalancing      Interface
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

최신 SSM Agent는 `ssmmessages`를 우선 사용하므로 `ec2messages` Endpoint는 만들지
않는다. CloudFormation과 IAM 프로비저닝은 VPC 외부의 GitHub Actions에서 실행한다.

`bedrock-mantle`은 현재 ap-northeast-2에서 VPC Endpoint Service를 제공하지 않아
생성하지 않는다. 향후 지원 리전으로 변경할 때 추가한다.

Interface Endpoint는 Endpoint와 AZ 단위로 시간당 비용이 발생한다. 현재 구성은
12개 서비스를 3개 AZ에 배치하므로 Endpoint ENI 36개가 생성된다.