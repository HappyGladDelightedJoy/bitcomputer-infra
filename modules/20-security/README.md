# 20-security

## 만드는 것

```
SG      RDS · ElastiCache · AmazonMQ · EFS · VPC 엔드포인트 · Bastion · ALB
IAM     Bastion 역할과 인스턴스 프로파일, GH Actions 역할
KMS     RDS 전용 고객 관리형 키 (alias/emr-platform-prod-rds), 자동 회전
ACM     us_east_1 alias.  Custom Domain 붙일 때
WAF     us_east_1 alias, 스코프 CLOUDFRONT
```

## SG 순환 참조를 피한다

클러스터 SG 는 `eksctl` 이 만들고 데이터 SG 는 Terraform 이 만든다. Terraform 이
클러스터 SG ID 를 참조하면 순환이 생기므로 **소스를 private app 서브넷 CIDR 로
준다.**

## Bastion SG

**인바운드 규칙이 없다.** SSM Session Manager 로만 붙으므로 열 포트가 없다.
VS Code 가 필요하면 SSM 포트포워드를 쓴다.

```bash
aws ssm start-session --target <instance-id> \
  --document-name AWS-StartPortForwardingSession \
  --parameters 'portNumber=22,localPortNumber=2222'
```

## ALB SG

CloudFront VPC Origin 이 닿아야 한다. 방법 둘이고 **B 가 더 좁다.**

| | 방법 | 시점 |
|---|---|---|
| A | CloudFront 관리형 Prefix List | 오리진 생성 전에도 가능 |
| B | Service-managed SG `CloudFront-VPCOrigins-Service-SG` | 오리진 생성 후에만 |

이름이 `CloudFront-VPCOrigins-Service-SG` 로 시작하는 SG 를 직접 만들지 않는다.
AWS 예약 패턴이다.

**NACL 아웃바운드가 ephemeral(1024-65535)을 허용해야 한다.** VPC Origin 은 NACL
인바운드는 평가하지 않지만 아웃바운드는 본다.
