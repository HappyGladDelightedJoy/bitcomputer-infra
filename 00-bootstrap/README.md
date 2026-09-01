# 00-bootstrap

state 를 담을 것을 만든다. **이 레이어만 로컬 state 를 쓴다** — 자기 자신을 담을
버킷을 만드는 중이라 원격에 둘 곳이 없다.

## 만드는 것

```
S3 버킷        emr-platform-tfstate-<account-id>
               버전 관리, SSE-S3(AES256), Public Access Block 전체, prevent_destroy
IAM OIDC       GitHub Actions 용. 장수명 액세스 키를 만들지 않는다
```

## 주의

**로컬 state 를 Git 에 커밋하지 않는다.** 분실하면 버킷 관리가 어려워지므로
암호화된 안전한 위치에 따로 백업하고, 이 작업 담당자를 제한한다.

DynamoDB 락 테이블은 만들지 않는다. `use_lockfile = true` 로 S3 가 직접 잠근다.
