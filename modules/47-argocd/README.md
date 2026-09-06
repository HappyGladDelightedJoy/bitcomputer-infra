# 47-argocd

EKS Capability for Argo CD(AWS 관리형)가 필요로 하는 AWS 자원. Argo CD 자체는
`eksctl create capability` 가 만들고(`eksctl/argocd-capability.yaml`),
Application 들은 `bitcomputer-gitops` 가 관리한다.

## 만드는 것

```
10-capability-role.tf   Capability Role. 신뢰 capabilities.eks.amazonaws.com
                        ECR pull(관리형 정책) + CodeConnections UseConnection(이 connection 만)
20-codeconnections.tf   GitHub CodeConnections connection (PENDING 으로 생성, 콘솔 승인 필요)
30-cluster-access.tf    capability 가 만든 access entry 에 AmazonEKSClusterAdminPolicy
                        (enable_cluster_access 로 게이팅)
```

## 왜 관리형인가

자체 호스팅 ArgoCD 는 클러스터 안에서 GitHub 를 읽어야 한다. 이 VPC 엔 NAT 도
GitHub 엔드포인트도 없다. 관리형은 AWS 컨트롤 플레인에서 돌며 소스 접근을
이 역할로 하고, private 엔드포인트만 있는 클러스터에 access entry 로 들어온다.
설계 문서 2.6절.

## 순서

```
1  environments/prod apply            역할 · connection(PENDING)          enable_argocd_cluster_access=false
2  콘솔: Developer Tools > Connections > <name_prefix>-github > GitHub 승인   -> AVAILABLE
3  Identity Center 인스턴스 + 사용자/그룹 (없으면 만든다. 로컬 사용자 미지원)
4  eksctl/argocd-capability.yaml 에 roleArn · idcInstanceArn · 사용자 id 채움
   eksctl create capability -f eksctl/argocd-capability.yaml -> ACTIVE
5  enable_argocd_cluster_access=true -> apply   access entry 에 정책 부착
6  (gitops) bootstrap/cluster-in-cluster.yaml · appproject-default.yaml · root-app.yaml apply
```

5 를 빼먹으면 capability 는 ACTIVE 인데 Application 이 전부 permission denied 다 -
AWS 가 access entry 에 아무 권한도 안 붙이기 때문이다.

## 입력 / 출력

```
입력   name_prefix · common_tags · cluster_name · github_owner · gitops_repository · enable_cluster_access
출력   capability_role_arn · codeconnections_connection_arn · codeconnections_connection_status
       gitops_repo_url (argocd/*.yaml 의 repoURL) · cluster_arn (cluster secret 의 server)
```

## 하지 않는 것

- Argo CD UI 용 VPC 엔드포인트(`com.amazonaws.<리전>.eks-capabilities`). 기본은 공개 URL +
  Identity Center 인증이다. VPC 안에서만 열고 싶으면 15-vpc-endpoints 에 추가하고
  capability 의 `networkConfiguration.elasticNetworkInterfaces.vpcEndpointId` 에 넣는다.
- Identity Center 인스턴스. 테라폼 자원이 아니다(`aws sso-admin create-instance`).
- 최소 권한 RBAC. CRD 를 Argo CD 가 설치하는 동안은 ClusterAdmin 이 필요하다.
