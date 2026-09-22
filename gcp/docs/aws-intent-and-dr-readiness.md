# AWS 설계 의도를 반영한 GCP DR

2026-09-20 변경은 코드와 로컬 검증이다. **이 변경으로 클라우드 적용·복제 시작·PoC를 실행하지 않았다.** 이전 단독 업무 PoC의 성공과 이번 HA·복제 경로의 검증은 별개다.

## 유지하는 의도와 GCP에서 달라지는 구현

| 의도 | GCP 구현 | 확인할 경계 |
| --- | --- | --- |
| 특정 AZ 장애에도 핵심 업무 유지 | regional GKE, 여러 존 Node Pool, 앱 HPA·PDB·분산, REGIONAL SQL/Filestore, STANDARD_HA Redis | 하나의 리전 전체 장애까지 보호하는 구성은 아니다 |
| NAT·일반 인터넷 egress 없음 | Private Google Access 전용 DNS/route, PSA, private GKE, 사설 Node/Bastion | VPN과 공개 HTTPS LB는 허용한 별도 목적의 경로 |
| AWS 상실 뒤 독립 운영 | GCS state, GCP IAM/Secret Manager, Artifact Registry 이미지·차트 사전 준비 | AWS ECR·Secrets Manager·관리형 Argo CD에 의존하지 않음 |
| 수동 DR | 담당자 결정 → writer 차단 → 데이터 판단/승격 → 앱 검증 → Route 53 수동 변경 | HPA/노드 확장이나 GCP 내 HA failover가 CSP 간 DR 결정을 대신하지 않음 |
| Pilot light | VPC·VPN·Cloud SQL·DMS 연속 복제와 복구 산출물 유지, GKE·Bastion·Redis·Filestore·edge 없음 | DB·VPN·저장소는 대기 중에도 과금되며 GKE와 런타임은 DR 선언 후 생성 |

AWS subnet은 AZ에 속하고 GCP subnet은 리전에 속한다. GCP 앱 subnet 하나를 여러 존의 GKE 노드가 공유할 수 있다. 따라서 subnet 개수를 AWS와 똑같이 늘리는 대신, 노드·Pod·데이터 서비스의 실제 장애 영역을 분리한다. 새 `gke/cluster-dr.yaml`의 존 목록을 기존 클러스터 설정에 덮어쓰면 일치 검사가 거절할 수 있다. 기존 노드 풀 변경은 별도 plan과 용량 검토 후 진행한다. [GCP VPC와 subnet](https://docs.cloud.google.com/vpc/docs/vpc), [regional GKE](https://docs.cloud.google.com/kubernetes-engine/docs/concepts/regional-clusters)

PDB는 drain/업그레이드 같은 자발적 중단을 제한한다. 갑작스러운 존 장애를 막거나 새 노드를 생성하지 않는다. HPA는 CPU 기준 앱 Pod 수를, GKE autoscaler는 스케줄되지 않는 Pod의 요청 자원 기준으로 노드를 늘린다. 최소 2개 앱 Pod와 3존 노드 예제를 제공하지만 남은 존의 quota·IP·노드 용량 및 장애 노드 감지 시간이 실제 복구 시간을 결정한다. 전체 존을 강제로 요구하는 `minDomains`나 특정 존 affinity를 두지 않는다. [Topology spread](https://kubernetes.io/docs/concepts/scheduling-eviction/topology-spread-constraints/), [PDB](https://kubernetes.io/docs/tasks/run-application/configure-pdb/)

## 기존 PoC에서 전환할 때

| 대상 | 전환 전에 할 일 |
| --- | --- |
| Cloud SQL ZONAL → REGIONAL | 독립 primary는 변경 영향 확인. 외부 replica는 생성 후 HA/non-HA 상호 전환이 불가하므로 새 대상·재적재 계획 필요 |
| Redis BASIC → STANDARD_HA | API/provider의 변경 가능 범위와 교체 계획 확인. 새 인스턴스면 endpoint/AUTH/CA를 갱신하고 세션 재로그인 정책 적용 |
| Filestore BASIC → REGIONAL | tier/location 변경은 기존 파일을 자동 이전하지 않음. 새 저장소 → 파일 복사·검증 → PV/PVC 전환 계획이 필요 |
| PV의 region/zone handle | 기존 PV의 CSI source는 변경 불가. Retain으로 보존하고 새 PV/PVC로 이관; 운영 PVC를 강제 삭제하지 않음 |
| 앱 HPA | Deployment의 `replicas` 필드를 생략해 HPA가 수를 관리. 앱 prepare 단계에는 HPA/PDB도 없음 |

데이터 삭제 보호는 유지한다. 기존 PoC를 그대로 유지할 때에는 단일 존 선택값을 명시한 override를 사용하고, 새 운영 기본값이 나온다고 즉시 apply하지 않는다. 기존 DB를 보존하면서 진짜 외부 복제 대상은 별도 이름/관리 범위로 준비한다. 같은 root/state의 `name`만 바꾸면 기존 리소스의 교체 계획이 나올 수 있으므로 신규 데이터 대상 추가·이관 계획을 먼저 작성한다.

Bastion은 운영 진입점이며 현재 한 존에 있다. 그 존이 중단되면 실행 중인 앱의 데이터 경로는 유지되지만 IAP 관리 접속은 복구해야 한다. GCS state와 고정 이미지로 관리 경로를 재구축할 절차·권한을 확보한다. 이번 변경이 Bastion까지 자동 다중 존 장애 전환하게 만드는 것은 아니다.

REGIONAL Filestore의 최소 버전보다 GKE Gateway Cloud CDN 요구사항이 더 높다. 현재 차트는 `GCPHTTPFilter`를 사용하므로 **GKE 1.35.2-gke.1751000 이상**만 허용한다. 실제 적용 전 live master/node 버전, Filestore CSI 마운트, Gateway의 필터 수용 상태를 함께 검증한다.

## VPN·복제의 책임 경계

```text
DMS private connection → PSA → GCP Cloud Router/HA VPN
  → AWS VPN/VGW 또는 기존 라우터 → RDS private IP:3306
RDS의 초기 데이터·ROW binlog → DMS continuous job → 기존의 빈 Cloud SQL에 적용
```

- GCP 코드는 GCP HA VPN/Cloud Router, 빈 Cloud SQL, DMS source·destination profile과 continuous job을 만든다. AWS Customer Gateway·VPN·라우트·RDS SG는 AWS Terraform이 관리한다.
- AWS가 반환할 대역에는 **Cloud SQL이 사용하는 PSA 할당 대역**이 포함되어야 한다. RDS SG의 inbound TCP 3306도 해당 범위를 허용한다. Cloud SQL의 outbound IP가 고정이라고 가정하지 않는다. Bastion IP 하나의 접속 성공으로 Cloud SQL 복제 연결을 검증했다고 보지 않는다.
- GCP는 AWS 사설 CIDR만 수신하고 default route는 받지 않는다. Service Networking peering의 custom route 교환과 Cloud Router의 PSA 광고가 필요하다. VPN이 인터넷 egress 경로가 되지 않도록 AWS 쪽도 목적지·반환 경로를 제한한다.
- RDS의 ROW binlog, 보존 시간, 초기 적재 방법, 사용자 권한, TLS CA 및 현재 endpoint IP를 확인한다. RDS failover로 IP가 바뀌면 source 설정 재검증이 필요하다. [Cloud SQL 외부 복제](https://docs.cloud.google.com/sql/docs/mysql/replication/configure-replication-from-external)

`binlog`는 MySQL 변경 기록이고 `CDC`는 그 변경을 지속해서 전달·적용하는 처리 방식이다. `DMS`는 초기 적재와 CDC를 운영한다. Terraform의 `dms_lifecycle_phase`는 `PREPARED → REPLICATING → PROMOTED` 순서로 전환한다. `PREPARED`는 빈 destination과 `NOT_STARTED` job, `REPLICATING`은 DMS가 demote한 read replica와 실행 중 job, `PROMOTED`는 독립 primary와 완료된 job을 뜻한다. DMS가 destination을 demote하면 Cloud SQL 자동 백업이 꺼지는 것은 정상이며 복제 중 Terraform도 같은 상태를 선언한다. 자동 백업은 DMS 승격으로 primary가 된 뒤 전용 조정 plan으로 복원한다. 시작 plan은 DMS job 한 건 외의 변경을 거부한다. source 비밀번호와 선택적 client key는 sensitive지만 암호화된 GCS state에는 저장되므로 state IAM을 제한한다.

## DB 밖의 데이터와 산출물

| 내용 | 장애 전에 준비할 것 | DR 중 확인 |
| --- | --- | --- |
| 환자·내원·진료·처방·진단서 메타데이터 | 일관된 초기 적재 + binlog 연속 복제 | 마지막 적용 위치·지연·중단 여부, 주요 행과 업무 관계 |
| PDF·이미지 파일 | 원본 경로 목록, 별도 복사 경로, checksum manifest | DB 참조 경로와 실제 파일, 크기·해시·접근 권한 |
| Redis | GCP AUTH/TLS/CA, 세션·캐시 재생성 정책 | 재로그인, 캐시 miss, 재접속; MySQL 복제로 복사되지 않음 |
| 시크릿 | GCP Secret Manager에 앱 사용자/JWT/Redis 설정 사전 등록 | ESO 동기화와 사용 중인 Pod 설정·인증서 유효기간 |
| 앱 이미지 | AR images의 frontend/API digest, Redis/DR 호환 앱 revision | AWS ECR 없이 pull 가능 |
| 플랫폼 이미지·차트 | AR mirror의 SQL Proxy/ESO, AR charts의 DR/ESO 차트 | immutable 버전·digest와 chart/values 일치 |
| 운영 도구 | Bastion 이미지, gcloud/Helm/kubectl 및 GCS 도구 묶음 | GitHub·공용 패키지 저장소 다운로드 없이 활성화 |

파일 동기화는 DB와 원자적으로 이루어지지 않는다. 사전 전체 복사 후 변경분을 주기적으로 옮기고, immutable 파일명을 사용하거나 덮어쓰기·삭제의 처리 규칙을 정해야 한다. 초기에는 삭제 전파를 자동 적용하지 않는다. source EFS/PVC 실제 위치를 확인한 뒤 VPN으로 제한된 파일 복사 경로를 구성하거나 GCS의 보존된 사본을 준비한다. strict Pilot Light에는 GKE와 Bastion이 없으므로 연속 파일 복제가 필요하면 별도 관리형 실행 주체나 외부 작업 절차를 정해야 한다. 이번 코드가 파일 복제 서비스를 설치한 것은 아니다.

## 사람이 승인하는 전환과 복귀

Failover는 외부 장애 증거, 복제 중단 시각/미적용 범위, GCP 용량, 파일 준비도를 모아 결정한다. AWS 상태를 조회하지 못하는 상황에서도 복구 뒤 기존 AWS writer가 다시 서비스하지 않도록 fencing 절차와 재가동 제한을 남긴다. Route 53 변경만으로 기존 접속·DNS cache의 쓰기가 차단되지는 않는다.

DMS migration job을 운영자가 승격하면 기존 Cloud SQL destination이 독립된 쓰기 DB가 된다. 이 승격은 수동·단방향이며 Terraform 플래그만으로 되돌리지 않는다. 앱 활성화와 합성 업무 검증 후 DNS를 전환한다. Failback은 GCP를 현재 원본으로 두고 AWS DB/파일을 역동기화한 뒤, GCP 쓰기 중지 → 최종 delta 확인 → AWS 업무 검증 → DNS 복귀 순서다. [상세 failover/failback 런북](runbook.md)

GCP DR 범위에는 별도 Observability·알림 정책을 만들지 않는다. failover 판단 시 운영자가 Cloud SQL 복제 상태, 마지막 적용 위치, VPN/BGP 상태와 합성 트랜잭션 결과를 직접 확인해 증거 파일에 기록한다. 지연 0초 한 번만으로 손실 없음이나 파일 정합성을 증명하지 않으며, **현재 복제 지연을 몇 초라고 측정하거나 보장한 결과는 없다.**
