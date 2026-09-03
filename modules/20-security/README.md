# 20-security

## 만드는 것

```
파일                     자원
10-security-groups.tf   데이터 SG(RDS·ElastiCache·AmazonMQ·EFS 공용), Bastion SG
20-kms.tf               RDS 전용 고객 관리형 키 (alias/<name_prefix>-rds), 자동 회전
30-iam-bastion.tf       Bastion IAM Role · Instance Profile
40-waf.tf               CloudFront용 WebACL (us_east_1 alias, 스코프 CLOUDFRONT)
50-acm.tf               CloudFront용 ACM 인증서 (us_east_1 alias, DNS 검증)
```

VPC 엔드포인트 SG는 `15-vpc-endpoints` 모듈이, GitHub Actions 역할은
`00-bootstrap`이 만든다 — 이 모듈은 데이터 계층과 CloudFront/Bastion 보안
자원만 담당한다. ALB 전용 SG는 별도로 만들지 않는다(아래 참고).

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

## 데이터 SG 포트

```text
3306   MySQL (RDS)
6379   Redis (ElastiCache, 평문 — transit 암호화는 30-data README 참고)
5671   AMQPS (AmazonMQ, TLS)
2049   NFS (EFS)
```

넷 다 소스는 Private App Subnet CIDR 3개다. 자원별로 SG를 쪼개지 않고 하나로
묶은 이유는 소스가 항상 같아서 쪼개도 규칙이 반복될 뿐이기 때문이다. Egress는
만들지 않는다 — SG가 Stateful이라 허용된 Ingress의 응답은 그대로 통과한다.

## KMS 삭제 대기

**30일**로 둔다. RDS를 실수로 지워도 최종 스냅샷이 이 키로 암호화되어 있으므로
스냅샷을 복구하려면 키가 살아 있어야 한다. 즉시 삭제하면 스냅샷도 함께
복구 불가능해진다.

## us_east_1 alias

이 모듈은 `configuration_aliases = [aws.us_east_1]`을 선언해 Root Module의
us-east-1 provider를 받는다. 모듈만 따로 `terraform validate`할 수 없는 이유가
이것이다 — alias provider는 호출하는 쪽(Root Module)이 넘겨줘야 하므로, 이
모듈만 독립된 root로 두면 provider가 없어서 실패한다.

## 입력 / 출력

```text
입력   name_prefix · common_tags · vpc_id · private_app_subnet_cidrs · domain_name(기본 "")
출력   data_sg_id · bastion_sg_id · bastion_instance_profile_name · rds_kms_key_arn
       waf_web_acl_arn · acm_certificate_arn(domain_name 없으면 null) · acm_validation_records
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
