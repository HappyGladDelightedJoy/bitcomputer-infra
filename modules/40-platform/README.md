# 40-platform

## 만드는 것

```
10-bastion.tf           Bastion EC2, 인스턴스 프로파일 연결
20-cloudfront.tf        CloudFront 배포와 VPC Origin
30-waf-association.tf   WAF 를 CloudFront 에 연결
```

## 두 단계로 나뉜다

**Bastion 은 먼저, CloudFront 는 맨 마지막이다.**

```
10-network → 20-security → 40-platform(Bastion) → 30-data
→ eksctl → ArgoCD → Gateway  (컨트롤러가 ALB 를 만든다)
→ 40-platform(CloudFront)
```

CloudFront Origin 에 ALB 가 필요한데 그것은 Gateway API 컨트롤러가 만든다.
**한 번에 apply 하면 실패한다.**

## Bastion

```
Amazon Linux 2023 · t3.medium · gp3 20GB
private 서브넷.  공인 IP 없음.  인바운드 규칙 없음
User data: AWS CLI · kubectl · Helm · eksctl · Git · jq · SSM Agent 확인
```

**User data 에서 `eksctl create cluster` 를 실행하지 않는다.** 도구만 설치한다.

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
