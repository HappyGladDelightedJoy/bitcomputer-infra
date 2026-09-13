# GitOps prod snapshot

`bitcomputer-gitops` main `ac44eb0` (2026-09-11, 5th prod build) 에서 그대로 복사한 파일이다.
`tests/test_gitops_values.py` 가 임시 디렉터리로 복사해 값 쓰기를 시험한다.

빌드마다 바뀌는 식별자가 들어 있는 파일만 담았다: `envs/prod/values.yaml`, `argocd/*`,
`bootstrap/*`. 차트와 플랫폼 리소스는 `tests/fixtures/gitops` 에 있다.
