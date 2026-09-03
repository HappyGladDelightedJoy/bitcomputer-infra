# 40-platform

## 만드는 것

```
10-bastion.tf           Bastion EC2, 인스턴스 프로파일 연결
20-cloudfront.tf        CloudFront 배포와 VPC Origin (count = enable_cloudfront)
30-waf-association.tf   자원 없음. WAF-CloudFront 연결 방식 설명만
```

## 두 단계로 나뉜다

**Bastion은 먼저, CloudFront는 맨 마지막이다.**

```
10-network → 20-security → 40-platform(Bastion) → 30-data
→ eksctl EKS → 45-karpenter → ArgoCD → Gateway  (컨트롤러가 ALB를 만든다)
→ 40-platform(CloudFront, enable_cloudfront=true alb_arn=...)
```

CloudFront Origin에 ALB가 필요한데 그것은 Gateway API 컨트롤러가 클러스터
안에서 만든다. **한 번에 apply하면 실패한다** - `enable_cloudfront=false`로
먼저 만들고, ALB가 생긴 뒤 `enable_cloudfront=true alb_arn=<ALB ARN>`으로
다시 apply한다.

## Bastion

```
Amazon Linux 2023 (SSM 파라미터로 항상 최신) · t3.medium · gp3 20GB 암호화
Private App Subnet(AZ a). 공인 IP 없음. 인바운드 규칙 없음(20-security의 bastion_sg)
IMDSv2 강제(metadata_options.http_tokens = required)
```

Bastion에 접속한 사용자는 인스턴스 프로파일 권한을 그대로 쓴다. 그래서 IAM은
최소 권한으로 좁힌다(20-security 모듈).

```bash
aws ssm start-session --target <instance-id>
```

### user_data가 하는 일 (설계와 다른 부분)

**설계 문서는 user_data에서 dnf로 git·jq를, 바이너리로 kubectl·helm·eksctl을
설치하는 것을 가정했다. 실제로는 SSM Agent 재확인 한 줄만 실행하는 것으로
줄였다.**

이유: 이 인스턴스가 있는 Private App Subnet에는 NAT가 없고, `15-vpc-endpoints`가
만드는 Interface/Gateway Endpoint 목록에는 `dnf`가 참조하는 AL2023 패키지
저장소도, `dl.k8s.io`·`get.helm.sh`·GitHub Releases(eksctl)도 들어 있지
않다. 즉 user_data가 부팅 시점에 실행되는 동안은 이 모든 설치가 그냥
타임아웃 없이 조용히 실패한다 - EC2 콘솔에는 인스턴스가 정상(running)으로
보이는데 도구는 하나도 안 깔린 상태가 된다. 이런 실패는 나중에 Bastion에
접속해 `kubectl`을 쳐 봐야만 드러난다.

그래서 user_data는 최소한으로 줄이고, 설치는 아래 수동 절차로 옮겼다.

### 도구 설치 (운영자가 SSM 세션에서 손으로)

```bash
aws ssm start-session --target <instance-id>
```

**S3 Gateway Endpoint로 닿는 것만 이 세션 안에서 바로 된다.** 나머지는
인터넷이 있는 다른 곳에서 받아 S3를 거쳐 옮긴다.

```bash
# 1) 인터넷이 있는 곳(노트북)에서 바이너리를 받아 이미 있는 버킷에 올린다.
#    (예: 30-data 모듈이 만드는 로그 버킷. 별도 버킷을 새로 만들 필요 없다)
curl -LO "https://dl.k8s.io/release/v1.34.0/bin/linux/amd64/kubectl"
curl -LO "https://get.helm.sh/helm-v3.16.0-linux-amd64.tar.gz"
curl -LO "https://github.com/eksctl-io/eksctl/releases/latest/download/eksctl_Linux_amd64.tar.gz"
aws s3 cp kubectl                       s3://<logs-bucket>/bastion-tools/kubectl
aws s3 cp helm-v3.16.0-linux-amd64.tar.gz s3://<logs-bucket>/bastion-tools/helm.tar.gz
aws s3 cp eksctl_Linux_amd64.tar.gz     s3://<logs-bucket>/bastion-tools/eksctl.tar.gz

# 2) SSM 세션 안(Bastion)에서 S3 Gateway Endpoint로 받는다.
aws s3 cp s3://<logs-bucket>/bastion-tools/kubectl /usr/local/bin/kubectl
aws s3 cp s3://<logs-bucket>/bastion-tools/helm.tar.gz /tmp/helm.tar.gz
aws s3 cp s3://<logs-bucket>/bastion-tools/eksctl.tar.gz /tmp/eksctl.tar.gz
chmod +x /usr/local/bin/kubectl
tar -xzf /tmp/helm.tar.gz -C /tmp && mv /tmp/linux-amd64/helm /usr/local/bin/helm
tar -xzf /tmp/eksctl.tar.gz -C /usr/local/bin

# 3) 클러스터가 생긴 뒤에만 된다 (eks Interface Endpoint가 있다).
aws eks update-kubeconfig --name <cluster_name> --region ap-northeast-2
```

`git`·`jq`는 `dnf install git jq`를 먼저 시도해 본다 - AL2023 패키지 저장소가
S3 기반 CDN이라 리전에 따라 S3 Gateway Endpoint만으로 닿는 경우가 있다.
안 되면 위와 같은 방식(다른 곳에서 받아 S3로 중계)으로 옮긴다.

## CloudFront

```
진입점    /*        → VPC Origin → Private ALB (http-only, 엣지에서 TLS 종료)
캐시      관리형 정책 CachingDisabled (4135ea2d-c560-4c4e-b0f0-3a0e0d5e2d7c)
오리진 요청  관리형 정책 AllViewer (216adef6-5c7f-47e4-b989-5492eafa07d3) - 쿠키 전달 필수
WAF      us-east-1 스코프 CLOUDFRONT. web_acl_id로만 연결(별도 association 없음)
가격 등급  PriceClass_200
인증서    acm_certificate_arn이 있으면 그것, 없으면 CloudFront 기본 인증서
```

**단일 오리진이라 CORS·SameSite 재설계가 필요 없다.** 프론트와 API가 같은 도메인
아래 있다. 프론트 이미지가 환경 무관한 것도 이 구조 덕분이다 — 갈라 두면 프론트를
도메인마다 다시 빌드해야 한다.

**gRPC와 Lambda@Edge 오리진 트리거는 VPC Origin에서 지원되지 않는다.** 둘 다
우리와 무관하다.

`enable_cloudfront = true`인데 `alb_arn`이 비어 있으면 `alb_arn` 변수의
validation이 apply 전에 막는다.
