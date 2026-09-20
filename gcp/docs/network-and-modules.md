# AWS와 GCP의 모듈 및 통신 비교

AWS `environments/prod/30-modules.tf`는 리소스 구현을 각 모듈에 맡기고 output을 연결합니다. 기존 GCP 초안에서 IAM/Bastion 등을 root에 직접 둔 부분은 이 형식과 달랐습니다. 현재 GCP root도 `30-modules.tf`에서 모듈을 조합합니다. `.tf` 파일을 나누는 것 자체는 별도 state나 실행 순서를 만들지 않습니다.

| 역할 | 실제 AWS 코드 | 현재 GCP 코드 |
| --- | --- | --- |
| VPC·사설 연결 | modules/10-network, 15-vpc-endpoints | modules/10-network: VPC/PGA/DNS/PSA/방화벽 |
| IAM·접근 제어 | modules/20-security, 일부 IAM은 기능 소유 모듈 | modules/20-security: SA·IAM·WI, instance-access: IAP/OS Login |
| DB·캐시·파일 | modules/30-data | modules/30-data: Cloud SQL·Memorystore·Filestore |
| Bastion·사용자 진입점 | modules/40-platform; 인증서는 20-security | modules/40-platform: Bastion·고정 IP·Certificate Manager·Cloud Armor |
| 앱 저장소 접근 | modules/50-app | modules/50-app: 앱 GCS·Secret Manager·접근 권한 |
| 관측 | modules/60-observability, 데이터 경보 일부는 30-data | modules/60-observability: instance별 SQL CPU·복제 상태 경보 |
| 클라우드 간 연결 | AWS 측 피어 별도 구성 | modules/25-vpn: GCP HA VPN·Cloud Router·BGP |

번호와 책임을 최대한 맞췄지만 리소스를 일대일 복사하지는 않습니다. GCP에는 AWS Karpenter/관리형 Argo CD 모듈을 그대로 만들지 않습니다. GKE autoscaler와 사람이 실행하는 Helm 배포를 사용합니다. 모듈 수가 서비스 수나 완성도를 뜻하지 않습니다.

## 사용자 요청

```text
브라우저 → Route 53에서 GCP 글로벌 IP 조회(사람이 전환)
  → 글로벌 외부 Application Load Balancer: TLS 종료 + Cloud Armor
  → GKE Gateway/HTTPRoute의 규칙에 따른 NEG의 사설 Pod IP
      /      → frontend:3000
      /api   → spring-boot:8080
                  → localhost:3306 Cloud SQL Auth Proxy → PSA 사설 Cloud SQL:3307
                  → PSA 사설 Memorystore:6378 (AUTH + TLS)
                  → Filestore CSI PV/PVC → PSA NFS 공유 파일
```

Gateway와 HTTPRoute는 트래픽을 직접 중계하는 Pod가 아니라 Google 관리형 LB를 구성하는 Kubernetes 선언입니다. Kubernetes Service는 백엔드 선택·포트 정보를 제공하고, GKE Gateway는 NEG를 통해 Pod에 연결합니다. 일반적인 모든 요청이 Service ClusterIP를 거쳐 프록시된다고 설명하지 않습니다.

SQL의 네트워크 접속은 Auth Proxy의 IAM(Workload Identity + cloudsql.client), 실제 SQL 권한은 DB 사용자/비밀번호가 담당합니다. Proxy는 동일 Pod localhost만 수신하며 Google API로 단기 인증서를 받고 사설 DB로 TLS 연결합니다. JDBC의 localhost 구간 sslMode=DISABLED는 Pod 밖 DB 연결의 TLS를 끄는 설정이 아닙니다.

Redis는 앱 사용자 인증과 다른 계층인 Redis AUTH + TLS CA 검증을 수행합니다. 사용자 로그인/권한 판단은 기존 EMR의 JWT·권한 정책이 담당합니다. 파일은 POSIX UID/GID와 NFS export·Kubernetes PVC 권한으로 접근하며, 앱 GCS bucket이 파일시스템 마운트를 자동 대체하지 않습니다.

## NAT 없이 필요한 통신

| 호출 | 경로 | 인증/제어 |
| --- | --- | --- |
| Node → Artifact Registry | *.pkg.dev DNS → 199.36.153.8/30 → Private Google Access | node SA의 repository reader |
| Bastion → GCS/Registry/Google API | 같은 PGA 경로 | Bastion SA의 리소스별 역할 |
| ESO → Secret Manager | GKE metadata → Google API PGA | ESO KSA → GSA, 해당 secret accessor |
| SQL Proxy → SQL Admin API | Google API PGA | app KSA → GSA, cloudsql.client |
| 앱 → Cloud SQL/Redis/Filestore 데이터 | PSA peering을 통해 할당한 사설 주소 | DB 계정·TLS / Redis AUTH·TLS / NFS export |
| Bastion → GKE API | private control-plane endpoint | Bastion /32, IAM·Kubernetes 권한 |
| 운영자 → Bastion | IAP 터널 → 사설 VM TCP22 | IAP 대역 방화벽 + IAM + OS Login |
| RDS ↔ Cloud SQL 복제 | AWS VPN ↔ GCP HA VPN + Cloud Router + PSA 경로 | BGP allowlist·반환 경로·RDS 접근 및 복제 계정 |

PGA를 켜는 것만으로 끝나지 않아 사설 DNS, VIP 전용 route, 443 허용 규칙을 함께 구성했습니다. VIP route의 next hop 이름이 `default-internet-gateway`여도 이 구성에서 목적지는 Google API VIP /30뿐이며 일반 인터넷 기본 route는 없습니다. `github.com`, Docker Hub, Datadog SaaS로 나가는 일반 통로가 생기지 않습니다.

PSA는 관리형 서비스의 producer VPC와 peering하는 방식입니다. 이 구현은 **VPN + PSA**이며 PSC endpoint를 생성하지 않습니다. AWS Interface Endpoint처럼 API별·AZ별 ENI를 만드는 형태가 아닙니다. VPN gateway의 공용 터널 IP나 사용자용 글로벌 LB IP는 Node/Bastion의 공인 IP 또는 NAT와 역할이 다릅니다.

## 범위와 확인 상태

기반 Terraform, 핵심 서비스 차트, ESO 설정, 미러링, 수동 활성화 가드는 코드로 연결됐습니다. SQL users·secret 값·도메인 DNS 인증·실제 데이터 복제·파일 이관은 계정별 운영 입력이며, 실제 구축·업무 PoC가 필요합니다. Cloud Armor 기본 요청 제한이나 SQL 경보를 AWS의 전체 WAF/Datadog 구성과 동등하다고 표현하지 않습니다.

GCP subnet은 regional이므로 여러 존의 노드가 같은 앱 subnet을 사용할 수 있습니다. subnet 수를 늘리는 대신 SQL/Redis/Filestore와 실제 Pod의 장애 영역을 분리합니다. [AWS 설계 의도 반영](aws-intent-and-dr-readiness.md)에 HA 구성 및 AWS 측 VPN·RDS 설정의 책임 경계를 정리했습니다.

배포 명령은 [서비스 런북](service-deployment.md), 최초 기반 준비는 [구축 런북](runbook.md)을 따릅니다.

## GCP 사설 GitOps 추가

`45-gitops` 모듈은 Developer Connect 연결·repository link·Git/OCI reader를 관리합니다. `10-network`의 PGA private DNS에 `developerconnect.dev`가 추가됐습니다. 방화벽의 일반 인터넷 deny 및 기존 private VIP 허용은 유지합니다. Argo/ESO bootstrap, GitHub OIDC 게시, 노드 0 이후 복구는 [GitOps 런북](gitops-pilot-light.md)을 따릅니다.
