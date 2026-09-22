# GCP AWS-style local operations

Goal: preserve local Terraform -> Bastion cluster -> Terraform bindings -> GitOps,
while removing repeated input-file ordering, digest copying and IAP transport.

User approved this scope in the conversation; no cloud apply, promotion, DNS change,
PR or merge is authorized by this implementation task.

- [x] Add tested stage contract and local_inputs.py, matching the AWS naming.
  Register existing ordered tfvars once, never parse/rewrite secret HCL. Generate
  a last stage overlay; reject incomplete VPN/DMS input and destructive plans.
  Pin backend identity, bind saved plans to source/input hashes, recheck live SQL
  role before apply. Do not require an AWS API or remote AWS state.
- [x] Generate release.json from existing publisher receipts and cluster YAML from
  Terraform output; preserve manual GitOps review. Add reviewed IAP bundle/runner
  using existing cluster.py and gitops_bootstrap.py, not another cluster owner.
- [x] Allow certificate preparation without runtime edge resources, preserve
  existing resource addresses/defaults. Prepare Git connection before disaster.
- [x] Test missing inputs, source drift, replica/primary transitions, reruns,
  secrets exclusion, command quoting and no AWS/Git mutations. Update runbook
  with first-time registration, phase commands and remaining approval boundaries.

Decision: do not generate app DB users or retrieve app credentials on the local
operator's behalf. They remain prerequisites checked before application writes.
Terraform plan/apply remains explicit, just as on AWS. No new CI workflow.
Baseline: 148 tests discovered; missing PyYAML in host runtime, installing the
repository's pinned dependency in ignored build/venv before re-running.

Verification (2026-09-23 KST): GCP Python suite 174 passed, Terraform DR mock
suite 46 passed, terraform validate/fmt-check and git diff --check passed.
Focused independent review findings were corrected: fingerprint inputs before
and after plan, reject extra release fields before Bastion transfer, and verify
the actual Developer Connect repository rather than a hardcoded GitHub repo.
Windows default encoding regression in a test was fixed with explicit UTF-8.
No live cloud apply, DB promotion, DNS change, push, PR or merge was performed.
Live IAP/GKE/GitOps rehearsal remains required before calling this DR-ready.

## Follow-up: AWS-equivalent preparation and smoke (2026-09-23)

Approved in chat: close the preparation gaps without a new deployment platform,
full business-test framework, live mutations or PR. Implemented certificate-only
DNS registration/ACTIVE check, artifact existence and version/image checks,
Redis AUTH/CA merge preserving existing app secrets, and remote Argo/ESO/Gateway
plus local candidate-IP HTTPS/Origin smoke. DB users, GitOps review/merge, SQL
promotion and traffic DNS remain explicit operator procedures as documented.

Final follow-up validation: 188 GCP Python tests, 45 AWS local-input regression
tests, 46 Terraform DR mock tests passed; format/diff checks passed. New behavior
was tested at command boundaries with fake cloud responses. Independent review
identified default curl configuration as a TLS-bypass risk; --disable is now the
first curl argument, with a regression test. No actual DNS/secret/GCP writes.

## Follow-up: node scaling and GitOps convergence (2026-09-23)

Approved after the AWS parity audit. The integrated cluster operation now
reconciles autoscaling policy without a forced resize; matching policies need
only a read. Platform and active smoke reject disabled or mismatched scaling.
Bootstrap/resume and smoke wait up to 20 minutes for required and dynamically
discovered child Applications. Reviewed Git revisions are checked on the root
and same-repository/branch child Git sources, including multi-source values.
Application workloads are not required by the initial standby GitOps wait.
GitOps checkout copying and human PR/merge remain unchanged.

Regression evidence: missing scaling reconciliation and false-ready smoke were
reproduced before changes. Independent review identified old healthy child
values despite a current root; a multi-source failing test preceded that fix.
Final suites: 198 GCP Python tests, 20 plan-policy Python tests and 364 AWS Python
tests passed; git diff --check passed. AWS tests were rerun with PYTHONUTF8=1
after a Windows subprocess encoding exception in the first run. No Terraform
changes in this follow-up; no cloud apply, promotion, DNS mutation, PR or merge.
