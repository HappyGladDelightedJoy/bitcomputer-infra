# GCP to AWS failback design

- Database: AWS DMS full-load-and-cdc, row validation enabled, task created stopped.
- Files: Filestore read-only precopy, GCP write fence, final rsync delta to fixed EFS paths.
- Safety: GitOps removes AWS workloads and seed jobs while storage and network remain.
- Evidence: DMS validation, business relationship checks, file manifest checksum, smoke test.
- Cutover: recent operator evidence, exact current Route 53 target check, atomic DNS change.
- Scope: no automatic failback decision and no GCP teardown.
