# 40-platform

## 만드는 것

```
10-bastion.tf           Bastion EC2, 인스턴스 프로파일 연결
20-cloudfront.tf        CloudFront 배포와 VPC Origin (enable_cloudfront로 조건부 생성)
21-cloudfront-alb-access.tf   선택적 CloudFront → ALB 접근 규칙s
30-waf-association.tf   자원 없음. WAF 연결 방식 설명
```

## 두 단계로 나뉜다

**Bastion 은 먼저, CloudFront 는 맨 마지막이다.**

```
10-network → 15-vpc-endpoints → 20-security
→ 40-platform(Bastion) → 30-data
→ eksctl EKS → 45-karpenter → ArgoCD → Gateway
→ 40-platform(CloudFront)
```

CloudFront Origin 에 ALB 가 필요한데 그것은 Gateway API 컨트롤러가 만든다.
**한 번에 apply 하면 실패한다.**

## Bastion

```
AMI             Amazon Linux 2023 최신 이미지(SSM Parameter 조회)
Instance Type   t3.medium
Root Volume     gp3 20GB, 암호화
Subnet          Private App Subnet의 첫 번째 AZ
Public IP       없음
Ingress         없음
접속 방식        SSM Session Manager
IMDS            IMDSv2 강제
```

User Data는 SSM Agent를 활성화하고 시작하는 작업만 수행한다. NAT가 없으므로
Kubernetes 운영 도구는 자동 설치하지 않고, 추후 Private S3를 통해 수동 설치한다.

Bastion 에 접속한 사용자는 인스턴스 프로파일 권한을 그대로 쓴다. 그래서 IAM 은
최소 권한으로 좁힌다.

## CloudFront

```
진입점    /*        → VPC Origin → Private ALB
WAF      us-east-1 스코프 CLOUDFRONT.  ALB 에는 붙이지 않는다
쿠키      전달 필수.  인증이 쿠키 기반이다
```

**단일 오리진이라 CORS·SameSite 재설계가 필요 없다.** 프론트와 API 가 같은 도메인
아래 있다. 프론트 이미지가 환경 무관한 것도 이 구조 덕분이다 — 갈라 두면 프론트를
도메인마다 다시 빌드해야 한다.

**gRPC 와 Lambda@Edge 오리진 트리거는 VPC Origin 에서 지원되지 않는다.** 둘 다
우리와 무관하다.

CloudFront는 기본적으로 비활성화한다. Private ALB가 생성된 뒤
`enable_cloudfront = true`와 `alb_arn`을 전달해 생성한다.

enable_cloudfront=true이면 CloudFront와 WAF를 생성한다.
manage_alb_ingress=true이면 지정한 ALB Security Group에 HTTP 80 접근 규칙을 추가한다.
false이면 ALB 접근 규칙을 외부에서 준비해야 한다.
