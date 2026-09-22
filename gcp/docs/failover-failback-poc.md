# GCP 업무·Failover·Failback PoC

**세 가지 모두 시험 가능하지만 검증 범위가 다르다.** GCP 앱 기동 성공은 DB 복제·파일 동기화·실제 도메인 전환 성공을 뜻하지 않는다. 이 변경에서는 코드를 준비하고 로컬 검증했으며, 실제 승격/업무/Route 53 전환을 실행하지 않았다.

| 시험 | 필요한 전제 | 성공 증거 |
|---|---|---|
| GCP 독립 업무 | AR 산출물, GCP 시크릿/DB/파일, Git proxy, GKE·ESO·Argo, 업무 계정 | 로그인→환자 등록→대기→상병 저장→진료 완료→수기 진단서 저장/다운로드 |
| AWS→GCP failover | 실제 복제된 합성 업무 데이터, 파일 복사, 단일 writer 차단, RPO 수용, GCP HTTPS 도메인 | AWS 업무/API/ECR 접근 없이 기존 데이터 조회 + GCP 신규 업무 저장 + DNS 전환 결과 |
| GCP→AWS failback | 복구한 AWS, 역방향 데이터 이관, GCP 쓰기 중지, 최종 증분·파일 checksum 대조 | GCP에서 만든 신규 진료·진단서가 AWS에서 조회됨 + 새 업무 성공 + DNS 복귀 |

## 안전한 리허설 경계

- 합성 환자·별도 리허설 도메인/DB/저장 경로를 사용한다. 공유 AWS/GCP 서비스를 통째로 삭제하거나 SG를 임의로 여는 방식으로 시험하지 않는다.
- 장애 시나리오는 GCP 측 앱과 배포가 AWS API/ECR/Secrets/S3를 참조할 수 없는 상태다. Route 53 변경만 운영자가 별도로 수행한다. 미리 받은 토큰/Pod 캐시만으로 성공했다고 판단하지 않도록 새 노드에서 pull한다.
- DNS 변경은 새 사용자의 목적지만 바꾼다. 기존 연결·DNS 캐시의 AWS 쓰기를 차단하지 못한다. 소스 쓰기 차단 증거가 없으면 전환 승인을 보류한다. 실제 AWS가 완전히 응답하지 않을 때에도 단순 "접속 실패"는 복구 후 split-brain 방지책이 아니다. 사전 쓰기 차단/외부 lease 또는 운영 통제안을 마련해야 한다.
- GKE/Cloud SQL 변경은 이 브랜치의 코드·입력·소유권 경계로 남긴다. PoC가 막혔다고 콘솔에서 방화벽/라우트/인스턴스 설정만 임의 변경하지 않는다.

## 1. DR 이전 준비

1. 기존 [복제 PoC](aws-gcp-replication-poc.md)를 운영 이름·별도 합성 데이터로 재실행한다. VPN 양방향/PSA 경로, binlog, TLS, SQL 복제 오류와 lag를 확인한다.
2. 마지막으로 복제된 합성 row의 source commit·target 관측 시각, binlog/GTID 위치, checksum을 저장한다. DB 서버의 서로 다른 시계를 단순 차감하지 않는다.
3. DB에 참조된 PDF와 파일을 GCP Filestore에 복사하고 파일별 checksum을 비교한다. 기존 DB CDC는 EFS/PDF 파일을 복제하지 않는다. 전량 복사 후 최종 증분 또는 별도 연속 복제 수단이 필요하다.
4. Redis의 세션/캐시를 어떤 범위로 유지할지 결정한다. 이 계획은 cross-cloud Redis 복제를 자동 제공하지 않는다. 재로그인을 허용하는지 확인한다.
5. GitHub 연결 승인, IAM, AR 3개 저장소의 산출물, Secret Manager 버전, TLS 인증서를 준비한다. 앱 로그에 실제 환자 정보·비밀값을 넣지 않는다.
6. Pilot Light plan에서 Bastion·GKE·Redis·Filestore·edge가 없고 VPN·Cloud SQL·DMS가 유지되는지 확인한다. GKE는 Terraform 밖의 리소스이므로 콘솔에도 없어야 한다.
7. Artifact Registry의 앱·플랫폼 이미지와 OCI 차트 digest, Secret Manager 버전, 파일 백업 checksum을 확인한다. 장애 시 GitHub/ECR/AWS Secrets에 의존하지 않는다.
8. 별도 리허설 환경에서 DR 선언부터 Terraform activation → Bastion → GKE create → Workload Identity 2차 apply → GitOps bootstrap까지 측정한다. 토큰 만료를 넘겨 Git/OCI 재접근도 확인한 뒤 리허설 GKE는 삭제한다.

## 2. Failover

1. 장애 선언 시각, 범위, 수동 전환 결정자를 기록한다. 전환 전 source 쓰기를 확실히 차단한다. 리허설에서는 AWS 서비스의 maintenance/쓰기 차단을 먼저 설정한 뒤 AWS 연결을 격리한다.
2. GCP에서 확인 가능한 replication 마지막 수신·적용 위치와 오류를 본다. AWS가 응답하지 않으면 원본 재조회나 lag=0을 성공 조건으로 강제할 수 없다. 마지막 확인점 이후의 손실 가능성을 명시하고 RPO를 수용한다.
3. 운영자가 DMS migration job을 승격해 Cloud SQL destination을 독립 primary로 만든다. API 완료, 쓰기 가능 상태, `instanceType`과 비어 있는 `masterInstanceName`을 확인한다. 이 스크립트들은 승격을 자동 실행하지 않는다.
4. `dms_lifecycle_phase="PROMOTED"`로 조정 plan을 만들고 전용 정책 검사로 no-op 또는 Cloud SQL 자동 백업 복원 한 건만 있는지 확인한 뒤 적용한다. DMS 승격이 PITR를 이미 활성화했다면 no-op이 정상이다. replace/destroy나 다른 변경이 있으면 적용하지 않는다. 완료된 DMS job을 `NOT_STARTED`로 되돌리는 것으로 failback이나 다음 DR 준비를 대신하지 않는다.
5. 같은 `gcp/dr` state에 activation overlay를 적용해 Bastion·Redis/Filestore·Git/edge 기반을 만든다. 이 overlay도 `PROMOTED`를 유지하며 Cloud SQL·VPN·DMS에 replace/destroy가 있으면 중단한다.
6. Bastion에서 GKE를 생성하고 credentials·platform smoke를 확인한다. Workload Identity 바인딩을 2차 apply한 뒤 Argo/ESO를 bootstrap하고 AR digest를 확인한다.
7. `gitops.py activation-values`로 live primary 확인 후 appEnabled=true 값을 생성한다. GitOps에 검토/사람 병합하고 Argo Sync, Gateway/HTTPRoute/NEG/backend health, Ready Pod를 확인한다.
8. 아직 일반 사용자 트래픽을 전환하기 전에 합성 계정으로 직접 GCP HTTPS origin을 시험한다. 로그인, 환자/대기/진료 조회, 새 진료 저장, 완료, 수기 진단서 저장/PDF를 검사한다. AI 기능은 의도한 비활성 응답을 내야 하며 MQ 없이 health가 정상이어야 한다.
9. 전환 증거 JSON을 채워 `dr_readiness.py`로 누락을 검사한 뒤 운영자가 Route 53을 GCP LB 주소로 변경한다. 실제 클라이언트 DNS/TLS/요청 목적지를 확인한다.
10. GCP에서 신규 진료·진단서·파일을 만들고 ID/버전/checksum을 남긴다. 이것이 failback의 필수 표본이다. RTO는 장애 선언부터 핵심 업무 외부 검증 성공까지 측정한다. DNS TTL만으로 종료 시각을 정하지 않는다.

## 3. Failback

1. AWS를 원래 코드/입력으로 복구하고 일반 사용자 쓰기는 계속 막아 둔다. 이미 쓰고 있는 GCP가 유일한 원본이다.
2. GCP→AWS 데이터를 이관한다. 첫 PoC는 **정지 시간을 허용하는 일관된 dump/import + 파일 복사**가 범위를 명확히 한다. 운영 중 역방향 CDC로 무중단에 가깝게 복귀하려면 별도의 MySQL/RDS 지원·GTID·권한 검증이 필요하며 현재 코드에 자동 역복제 서비스는 없다.
3. GCP를 maintenance/read-only로 전환하고 앱/배경 작업의 신규 쓰기를 중지한다. 마지막 commit 위치까지의 최종 DB 증분/일관 dump와 PDF·파일 증분을 AWS에 반영한다. 단순히 이전 AWS 데이터를 그대로 쓰지 않는다.
4. 환자/방문/진료/진단서 관계, 중복키, row count와 표본 checksum, GCP에서 새로 만든 데이터·PDF의 존재/내용을 대조한다. DB 데이터만 이관하고 파일을 누락하면 실패다.
5. AWS 서비스로 로그인·새 진료 저장·진단서 저장/다운로드를 검증하고 failback 증거를 승인받는다. DNS를 AWS로 복귀시킨 뒤 외부 업무 검증을 완료한다.
6. GCP는 쓰기 중지를 유지한다. AWS가 유일한 writer임을 확인하고 새로운 AWS→GCP 복제본을 구성/재시드한다. **승격됐던 GCP primary를 데이터 보존 확인 없이 삭제하거나 기존 replica로 되돌리지 않는다.**
7. GitOps `appEnabled=false` 반영과 데이터 보존·무트래픽을 확인한 뒤 `cluster.py delete`의 두 확인 플래그로 GKE를 삭제한다.
8. Terraform Pilot Light overlay를 적용해 Bastion·Redis·Filestore·Git/edge 활성화 리소스를 제거한다. VPN·Cloud SQL·DMS·복구 자산은 유지하고 다음 DR용 복제본은 별도로 재시드한다.

## 증거 도구의 한계

```sh
python gcp/scripts/dr_readiness.py --evidence failover-evidence.json --project PROJECT_ID
python gcp/scripts/dr_readiness.py --evidence failback-evidence.json --project PROJECT_ID
```

`deployment/*-evidence.json.example`은 모든 항목이 false인 빈 양식이다. 실제 evidence 파일/이슈 링크, 관측 시각(UTC), 승인자를 채운다. 최근 1시간 기록, source fencing, RPO 수용, 실제 업무·파일·DNS 준비 등이 없으면 실패한다. **도구는 입력 진위를 확인하거나 데이터/DR을 자동 검증하지 않는다.** 체크가 녹색이어도 운영자가 원본 증거를 검토해야 한다.

## 지금 남는 실계정 전제

- GitHub Developer Connect App 승인 및 Terraform/Git proxy 적용.
- 두 repo의 WIF environment/variables 설정과 최초 게시.
- 실제 GCP 입력값을 GitOps 브랜치에 반영하고 cold-start·토큰 갱신 실증.
- 전체 EMR DB/파일의 동기화·역이관 절차. 기존 작은 복제 표본 성공을 전체 업무 성공으로 확대 해석하지 않음.
- GCP 진입용 도메인·인증서·Route 53 권한. 도메인이 없으면 IAP/localhost 검증까지 가능하지만 공용 DNS failover 완료로 볼 수 없음.
- 합의한 RTO/RPO, 쓰기 차단 방식, PoC 대상/실행 창. 실제 공유 자원의 승격·DNS 변경은 실행 직전에 이 범위를 확인해야 함.
