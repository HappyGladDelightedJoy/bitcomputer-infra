# Final-fix report

## Scope

Implemented the bounded final-review fixes on `feat/gcp-dr-pilot-light` from base `5d0cea82d9f4e0be3169cf8970c700af21538f3b`.

- Added `allowPublicKeyRetrieval=true` to the loopback JDBC URL used between the Spring container and the same-Pod Cloud SQL Auth Proxy. `sslMode=DISABLED`, `127.0.0.1`, `--private-ip`, and the Proxy-to-Cloud SQL TLS path remain unchanged.
- Added `AUTH_COOKIE_SECURE: 'true'` for the HTTPS-only deployment.
- Changed both GKE backend access-log policies from `sampleRate: 1` to the integer-millionths value `1000000`.
- Documented the transport boundaries, Secure cookie setting, GKE sampling unit, and official Google Cloud sources.
- Added `nfs-common` as an immutable Bastion image prerequisite and `command -v mount.nfs` as its image verification; the runbook does not install it inside the closed VPC.

## Regression evidence

Command:

```powershell
python.exe -m unittest discover -s gcp/chart-tests -v
```

With the three rendered-chart regressions added before production changes, the suite ran 10 tests: the existing 7 passed and the new tests failed for the intended reasons.

- JDBC regression: rendered URL omitted `allowPublicKeyRetrieval=true`.
- Secure-cookie regression: rendered ConfigMap had no `AUTH_COOKIE_SECURE` key.
- Access-log regression: both rendered backend policies exposed `sampleRate: 1` instead of `1000000`.

After the minimal chart fixes, the same suite ran all 10 tests successfully (`Ran 10 tests`, `OK`).

## Files

- `gcp/deployment/chart/templates/config.yaml`
- `gcp/deployment/chart/templates/gateway.yaml`
- `gcp/chart-tests/test_chart.py`
- `gcp/docs/service-deployment.md`
- `gcp/docs/bastion-image.md`
- `.superpowers/sdd/service-completion-plan/final-fix-report.md`

No Terraform files were changed. No cloud calls, push, pull request, or merge were performed.
