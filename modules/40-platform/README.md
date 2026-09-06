# 40-platform

main의 SSM 전용 Private Bastion과 prod-layers의 조건부 CloudFront·EKS 접근 설정을 통합했다.

| 파일 | 구현 |
|---|---|
| 10-bastion.tf | AL2023, t3.medium, encrypted gp3 20GiB, public IP 없음, IMDSv2 |
| 20-cloudfront.tf | enable_cloudfront 이후 ALB 조회·VPC Origin·distribution 생성 |
| 30-waf-association.tf | WAF를 distribution.web_acl_id로 연결한다는 설명 |
| 40-bastion-eks-access.tf | EKS 생성 후 Bastion 역할의 access entry/cluster policy 연결 |

`bastion_subnet_id`, `bastion_security_group_id`, `bastion_instance_profile_name`은 main의 인터페이스를 유지한다. `bastion_private_ip` 출력은 private IP이며 instance ID와 구분한다.

Bastion user_data는 SSM Agent만 시작한다. kubectl/Helm/eksctl/git/jq 설치나 GitHub clone은 수행하지 않는다. NAT가 없으므로 도구와 manifest는 S3 bundle 등으로 반입하고 필요한 읽기 권한도 준비해야 한다. SSM 접속 성공이 도구 설치나 EKS 접근 권한을 보장하지 않는다.

`enable_bastion_cluster_access`는 EKS가 존재할 때 켠다. access entry와 함께 EKS cluster SG에 Bastion SG의 TCP/443 ingress를 연결한다. Kubernetes 권한과 네트워크 접근은 각각 필요하다. `enable_cloudfront`는 Gateway controller가 Internal ALB를 만든 뒤 `alb_arn`과 함께 켠다. 서로 독립된 게이트이므로 Bastion 접근을 먼저 준비할 수 있다.

CloudFront는 Managed-CachingDisabled로 캐시를 끄고 AllViewer로 쿠키·헤더·쿼리스트링을 전달한다. 기본 HTTPS 도메인 또는 검증된 us-east-1 ACM 인증서를 사용한다. 현재 VPC Origin→ALB 구간은 HTTP다. WAF는 ALB가 아니라 CloudFront distribution에 연결한다.

커스텀 domain_name을 사용하면 ACM DNS 검증을 먼저 완료해야 한다. Secret/환자 데이터가 캐시되거나 다른 사용자에게 노출되지 않는지 실제 로그인·업무 요청으로도 검증한다. 이 저장소의 mock test는 AWS cache policy ID와 단계별 생성 조건을 검사한다.
