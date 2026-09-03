# 03-data
BitComputer EMR 의 데이터 계층. RDS · EFS · S3 · ElastiCache · AmazonMQ ·
AWS Backup 을 담당한다. 상위 README 의 확정 사항을 따르며, 여기서는
이 계층에서만 결정·주의해야 할 것을 정리한다.

## 만드는 것

| 자원 | 사양 | 비고 |
|---|---|---|
| RDS MySQL | db.t3.medium, gp3 20GiB, Multi-AZ, 백업 7일 | private data 서브넷 |
| ElastiCache | cache.t3.medium | 엔진·복제 구성 확인 필요 |
| AmazonMQ | RabbitMQ 4.2, mq.m7g.medium x3 클러스터 | 3 AZ 필수 |
| EFS | (사이징 미확정) | private data 서브넷에 마운트 타깃 |
| S3 | 2개 | 용도·이름·정책 확인 필요 |
| AWS Backup | 계획 + selection | 태그 기반 대상 지정 |


## 배치

- 리전: `ap-northeast-2`, AZ `a`/`b`/`c`
- 서브넷: `private data` x3 (환경별 CIDR 은 10-network 에서 정의)
- 외부 통신: NAT 없음. 필요한 AWS 서비스는 10-network 의 VPC Endpoint 로 도달
- 접근 경로: private app 서브넷의 워크로드 및 Bastion 에서만 접근

---

## 의존

앞선 계층이 먼저 apply 되어야 한다.

```
10-network  → VPC, 서브넷, 라우팅, VPC 엔드포인트
20-security → KMS, IAM, 공통 SG
40-platform → Bastion (운영 접근 · 초기 마이그레이션 경로)
```

상위 계층 출력값은 remote state data source 로 참조한다. 참조 방식은
팀 컨벤션 확인.

---

## 자주 빠뜨리는 것

**SG 순환 참조.** RDS · ElastiCache · AmazonMQ · EFS 의 인바운드 SG 규칙에
`eksctl` 이 만드는 클러스터 SG ID 를 직접 참조하지 않는다. 참조하는 순간
"클러스터가 있어야 apply 되는데, apply 되어야 클러스터를 만들 수 있다"
는 순환이 생긴다. **소스는 private app 서브넷 CIDR 로 준다.**

**AWS Backup 대상 태그.** ArangoDB EBS 는 PVC 가 동적으로 만들어 볼륨 ID 를
Terraform 이 모른다. StorageClass 의 `tagSpecification` 과 AWS Backup
selection 의 태그 조건이 **완전히 같아야** 한다. 어긋나면 계획도 selection
도 성공하지만 실제 대상이 0건이 되고, 콘솔에서는 정상으로 보이므로
**복원 시도 전까지 발견되지 않는다.**

**AmazonMQ 3 AZ.** RabbitMQ 클러스터 모드는 3 AZ 서브넷을 요구한다.
private data 서브넷이 a/b/c 모두 존재해야 하며, 하나라도 빠지면 생성 실패.

**Multi-AZ RDS 변경 시 페일오버.** 인스턴스 클래스·엔진 마이너 버전 변경은
페일오버를 유발한다. 유지보수 창 밖에서 apply 하면 서비스 영향 가능.

**S3 삭제 방지 정책.** 상태 저장 성격의 버킷은 `prevent_destroy` 및
`force_destroy = false` 를 기본으로 검토. 팀 정책 확인.

**KMS 키 삭제 유예.** 데이터 자원용 CMK 는 삭제 대기 기간(기본 30일) 동안
연결 자원이 남아 있으면 완전 destroy 가 지연된다.

---

## 확인이 필요한 항목

상위 README 만으로 결정할 수 없어 담당자·팀 문서(앱 레포 `Docs/09`~`13`)
확인이 필요한 사항.

- **ElastiCache**: 엔진(Redis / Valkey / Memcached), 노드 수, 복제·클러스터 모드,
  자동 페일오버 사용 여부
- **EFS**: 성능 모드(General Purpose / Max I/O), Throughput 모드
  (Bursting / Provisioned / Elastic), 수명 주기(IA 전환)
- **S3 버킷 2개**: 각 용도, 이름 규칙, 버전 관리, 수명 주기, 암호화(SSE-S3 vs SSE-KMS),
  퍼블릭 액세스 차단, 액세스 로깅
- **RDS 부가 설정**: 파라미터 그룹, 슬로우 쿼리 로그, Performance Insights,
  Enhanced Monitoring, 초기 스키마·계정 관리 방식
- **자격증명 관리**: RDS · ElastiCache · MQ 의 계정·비밀번호를 Secrets Manager
  에 두고 ESO 로 노출할지 여부
- **AWS Backup 계획**: 백업 빈도, 보관 기간, 콜드 스토리지 전환, 리전 간 복제
- **KMS 키 정책**: 자원별 CMK 를 둘지 공통 CMK 를 재사용할지
- **태그 규칙**: `Project` / `Env` / `Owner` / `CostCenter` 등 조직 표준

## 주의

**로컬 state 를 Git 에 커밋하지 않는다.** 분실하면 버킷 관리가 어려워지므로
암호화된 안전한 위치에 따로 백업하고, 이 작업 담당자를 제한한다.

DynamoDB 락 테이블은 만들지 않는다. `use_lockfile = true` 로 S3 가 직접 잠근다.