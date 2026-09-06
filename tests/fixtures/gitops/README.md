# Offline GitOps fixture

Copied without modification from the reviewed `bitcomputer-gitops` source snapshot
at `d888670f1ae1c24e17529af327da2e9efaf75f1e` (`feat/helm-chart`, 2026-09-06).
This is test data, not a deployed GitOps checkout. Tests copy it into a temporary
directory before generating dev/prod overlays and rendering Helm templates.

Contains the actual bitcomputer chart, prod values, bootstrap/argocd YAML and
Karpenter/ESO resources. The large shared Gateway API CRD bundle is deliberately
not duplicated; its Application must retain the shared path.
