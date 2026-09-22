# Implementation plan

1. Add an AWS GitOps write fence and persistent schema safety settings.
2. Retain Cloud SQL full-row binlogs and add rsync to the reviewed bastion image contract.
3. Separate VPN DB and file CIDRs; add fixed EFS access points.
4. Add a private, stopped-by-default AWS DMS failback module with endpoint secrets and validation.
5. Add dry-run-first DB, file, validation, and Route 53 operator tools.
6. Verify Python, Helm, Terraform formatting, validation, and mock tests.
