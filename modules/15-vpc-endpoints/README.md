# 15-vpc-endpoints

Private App/Data subnet에서 NAT 없이 AWS 서비스에 접근할 경로를 만든다. S3 Gateway Endpoint는 두 route table에 연결하며, Interface Endpoint는 Private App subnet 3개에 생성하고 private DNS를 켠다.

기본 Interface 서비스 14개는 bedrock-runtime, ec2, ec2messages, ecr.api, ecr.dkr, eks, elasticfilesystem, elasticloadbalancing, logs, secretsmanager, sqs, ssm, ssmmessages, sts다. `enable_cloudwatch_observability=true`일 때 monitoring을 추가한다.

Endpoint SG는 private app CIDR의 TCP 443을 허용한다. Endpoint 경로와 IAM 권한은 별개이므로 호출자의 역할 권한도 필요하다.

- ECR API/DKR와 S3: private 노드의 이미지 인증·manifest·layer 수신.
- SSM/ssmmessages: SSM Agent와 Session Manager 경로. ec2messages는 이전 에이전트 호환을 위해 prod-layers에서 유지한 endpoint다. 최신 Agent가 반드시 두 messaging endpoint를 모두 요구한다는 뜻은 아니다.
- logs: VPC 내부 에이전트·앱의 CloudWatch Logs API 호출. 관리형 RDS/MQ 서비스가 로그를 내보내는 경로를 이 VPC Endpoint가 대신 구현하는 것은 아니다.
- monitoring: 선택적으로 CloudWatch metric API를 쓰는 내부 에이전트 경로. 이 flag만으로 애드온이 설치되지는 않는다.
- eks: EKS AWS API. Kubernetes API 서버의 private endpoint와는 구분한다.
- elasticfilesystem: EFS CSI의 AWS API. 실제 파일 I/O는 EFS mount target의 NFS 2049 경로다.

GitHub·일반 인터넷 registry 접근 경로는 제공하지 않는다. 이미지/차트·모델·도구의 사전 반입이 필요하다. 기본 14개 서비스를 3개 AZ에 배치하므로 Endpoint ENI는 42개이며, monitoring을 켜면 45개다. 배포 전 현재 리전의 지원 서비스와 비용을 확인한다.
