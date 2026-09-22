# GCP failback DMS

Cloud SQL MySQL을 source, AWS RDS MySQL을 target으로 하는 `full-load-and-cdc`
작업을 만든다. 생성만으로 작업이 시작되지 않는다. 스키마 준비, endpoint 연결
시험, GCP 쓰기 중지 승인을 확인한 뒤 `scripts/failback_db.py start`로 시작한다.

두 endpoint credential은 Secrets Manager ARN으로만 받는다. Source와 target
secret에는 `username`, `password`, `serverName`, `port`를 저장한다. RDS가 자동
생성한 master secret의 키는 `host`이므로 DMS endpoint에 직접 재사용하지 않는다.
먼저 `prepare_gcp_failback=true`로 만든 전용 secret을 수동으로 채운 뒤 DMS를 켠다.

모듈은 사설 복제 인스턴스가 VPC ENI를 관리할 수 있도록 AWS DMS 표준 역할인
`dms-vpc-role`과 `AmazonDMSVPCManagementRole` 연결도 함께 관리한다.
