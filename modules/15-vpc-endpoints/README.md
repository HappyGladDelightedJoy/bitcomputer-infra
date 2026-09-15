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

## Datadog AP1 PrivateLink

`enable_datadog_privatelink=true`일 때만 만든다(기본 false). NAT가 없어 OTel Collector가 Datadog으로 나갈 경로가 이것뿐이다. Datadog AP1은 Endpoint 서비스를 ap-northeast-1에만 두므로 `service_region = "ap-northeast-1"`인 교차 리전 Interface Endpoint이고, private DNS를 켜서 아래 호스트가 VPC 안의 사설 IP로 풀린다.

| 키 | Endpoint 서비스 | Private DNS |
|---|---|---|
| api | `com.amazonaws.vpce.ap-northeast-1.vpce-svc-008cd79a7a09e0a1e` | api.ap1.datadoghq.com |
| traces | `com.amazonaws.vpce.ap-northeast-1.vpce-svc-0a5d94b2e8f6e70fc` | trace.agent.ap1.datadoghq.com |
| logs | `com.amazonaws.vpce.ap-northeast-1.vpce-svc-08799aabff1cfd8a3` | http-intake.logs.ap1.datadoghq.com |

- OTel datadog exporter가 `site: ap1.datadoghq.com`에서 쓰는 세 호스트만 둔다. 지표도 api 호스트로 간다. metrics.agent·agent-http-intake 같은 Agent 전용 호스트는 이 VPC에서 풀리지 않는다.
- 교차 리전 PrivateLink는 AZ ID apne2-az2·apne2-az4를 지원하지 않는다. AZ 이름과 ID의 대응은 계정마다 달라 `aws_availability_zones`로 조회하고, AZ ID가 apne2-az1·apne2-az3인 Private App subnet에만 ENI를 둔다. 호출자는 `private_app_subnet_azs`에 subnet ID와 같은 순서의 AZ 이름을 넘긴다. a=az1·c=az3 대응이면 2개 AZ에 ENI 6개다.
- 전용 SG `<name_prefix>-datadog-vpce`는 private app CIDR의 TCP 443만 허용한다. AWS 서비스 Endpoint SG와 공유하지 않는다.
- 만드는 주체에 `vpce:AllowMultiRegion` 권한이 필요하다. CI 실행 역할은 PowerUserAccess로 이미 갖고 있다.
- 교차 리전 Endpoint는 CloudWatch 지표를 내지 않아 PacketsDropped 경보를 걸 수 없다. 경로는 Bastion에서 `getent hosts api.ap1.datadoghq.com`이 private app CIDR의 IP를 돌려주는지, Collector exporter 오류가 없는지로 확인한다.
- 비용은 Endpoint 시간 요금(3개 x AZ 수), 데이터 처리 요금, 리전 간 전송 요금이 붙는다.
