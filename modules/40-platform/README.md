# 40-platform

main의 SSM 전용 Private Bastion과 prod-layers의 조건부 CloudFront·EKS 접근 설정을 통합했다.

| 파일 | 구현 |
|---|---|
| 10-bastion.tf | AL2023, t3.medium, encrypted gp3 20GiB, public IP 없음, IMDSv2 |
| 20-cloudfront.tf | enable_cloudfront 이후 ALB 조회·VPC Origin·distribution 생성 |
| 30-waf-association.tf | WAF를 distribution.web_acl_id로 연결한다는 설명 |
| 40-bastion-eks-access.tf | EKS 생성 후 Bastion 역할의 access entry/cluster policy 및 SG 연결 |
| 50-bastion-tools.tf | 도구 버킷, 지정 객체 읽기, SSM 다운로드·SHA 검증·오프라인 설치 |
| 60-access-logs.tf | CloudFront v2 로그를 us-east-1 API로 S3에 전달 |

`bastion_subnet_id`, `bastion_security_group_id`, `bastion_instance_profile_name`은 main의 인터페이스를 유지한다. `bastion_private_ip` 출력은 private IP이며 instance ID와 구분한다.

Bastion user_data는 SSM Agent를 시작한다. `bastion_tools_bundle=null`이면 버킷/문서만 만들고, 업로드한 key와 SHA를 넣으면 kubectl/Helm/eksctl/AWS CLI를 설치한다. Linux x86_64용 번들과 필요한 manifest를 외부에서 준비한다. [설치 절차](../../docs/2026-09-06-data-completion.md#nat-없는-bastion-도구-설치)를 참고한다.

`enable_bastion_cluster_access`는 EKS가 존재할 때 켠다. access entry와 함께 EKS cluster SG에 Bastion SG의 TCP/443 ingress를 연결한다. Kubernetes 권한과 네트워크 접근은 각각 필요하다. `enable_cloudfront`는 Gateway controller가 Internal ALB를 만든 뒤 `alb_arn`과 함께 켠다. 서로 독립된 게이트이므로 Bastion 접근을 먼저 준비할 수 있다.

CloudFront는 Managed-CachingDisabled로 캐시를 끄고 AllViewer로 쿠키·헤더·쿼리스트링을 전달한다. 기본 HTTPS 도메인 또는 검증된 us-east-1 ACM 인증서를 사용한다. 현재 VPC Origin→ALB 구간은 HTTP다. WAF는 ALB가 아니라 CloudFront distribution에 연결한다.

커스텀 domain_name을 사용하면 ACM DNS 검증을 먼저 완료해야 한다. Secret/환자 데이터가 캐시되거나 다른 사용자에게 노출되지 않는지 실제 로그인·업무 요청으로도 검증한다. 이 저장소의 mock test는 AWS cache policy ID와 단계별 생성 조건을 검사한다.
