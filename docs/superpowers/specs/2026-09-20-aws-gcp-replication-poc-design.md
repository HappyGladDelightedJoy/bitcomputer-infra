# AWS–GCP 복제 연결 검증

사용자가 승인한 범위: 기존 `feat/gcp-dr-pilot-light`에서 AWS Terraform 연결 코드를 추가하고 실제 PoC를 수행한다. 실패는 원인을 확인하여 코드에 수정하고 재실행한다. PR·push·merge는 하지 않는다.

- AWS `987622176301`, 서울 prod state에 선택적 VPN 모듈을 추가한다. GCP HA VPN의 두 IP에 Customer Gateway 두 개와 VPN 연결 두 개(터널 네 개)를 연결한다.
- 기존 VPC·DB 주소와 리소스 소유권을 유지한다. 데이터 라우팅 테이블에는 명시한 GCP 사설 CIDR의 반환 경로만, RDS SG에는 복제 원본의 3306 접근만 추가한다. NAT나 기본 인터넷 경로를 추가하지 않는다.
- RDS 복제에 필요한 ROW binlog를 opt-in으로 선언한다. 사용자·binlog 보관 시간처럼 provider 밖의 DB 작업은 검증 가능한 운영 스크립트로 관리한다.
- GCP 기존 독립 primary와 앱은 보존한다. 같은 DR state의 선택적 검증 모듈로 별도 외부 복제본을 만든다. 기존 SQL/Redis/Filestore의 ZONAL/BASIC 설정은 이번 실행에서 유지한다.
- 초기 검증은 합성 데이터베이스만 대상으로 한다. provider가 제공하지 않는 source selectedObjects와 복제 시작 API는 저장소의 운영 코드가 입력을 검증하고 실행·재확인한다. 원문 비밀번호/PSK/토큰은 출력하거나 커밋하지 않는다.
- VPN/BGP, DB TLS, 초기 적재, INSERT/UPDATE/DELETE 도달과 commit 확인 이후 관측 지연을 검증한다. DNS 전환·복제본 승격·failback은 하지 않는다.
- apply 전에 saved plan의 변경 주소를 검토하고 삭제·교체·범위 밖 변경은 거부한다. 완료 후 state와 실제 구성이 일치하는지 확인한다.

GCP 외부 복제본은 Cloud SQL이 AWS RDS로 연결한다. 따라서 RDS가 보는 source는 GCP PSA 주소이며 역방향 라우팅과 RDS SG에 PSA 범위가 필요하다. PSC는 이번 PSA 기반 복제 경로의 필수 리소스가 아니다.
