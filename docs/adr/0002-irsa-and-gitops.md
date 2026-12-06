# ADR 0002: IRSA over node credentials, GitOps over kubectl

## Status
Accepted.

## Context
Pods that inherit the node IAM role can do anything the node can do, and
clusters mutated by hand drift from Git within weeks.

## Decision
- The application runs under its own ServiceAccount bound via IRSA to a
  dedicated IAM role scoped to its own SSM parameter path. The node role
  keeps only the three AWS-managed policies EKS requires.
- Delivery is GitOps: Argo CD syncs `k8s/overlays/prod` with prune and
  selfHeal. CI builds immutable ECR tags; the overlay's image tag is the
  release record.
- Secrets never enter Git. The committed Secret manifest is a placeholder
  shape; production values come from AWS Secrets Manager through External
  Secrets Operator.

## Consequences
- Compromising the app pod does not compromise the node or other workloads.
- Rollback is a Git revert of the image tag.
- Two extra platform components (Argo CD, External Secrets) must be
  installed before a real apply; they are listed as planned in the README.
