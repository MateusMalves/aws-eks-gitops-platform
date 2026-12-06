# ADR 0001: Nothing is deployed; Terraform is validated statically

## Status
Accepted.

## Context
This is a portfolio project. Applying the Terraform would create an EKS
cluster, NAT gateway, RDS and ElastiCache instances that bill by the hour
whether or not anyone uses them.

## Decision
The infrastructure code is written to production standards but is only
ever checked with `terraform fmt` and `terraform validate` (init with
`-backend=false`, no AWS credentials, no plan against a real account).
Kubernetes manifests are validated structurally in Python. The API runs
locally via Docker Compose or SQLite + fakeredis in tests.

## Consequences
- Zero AWS cost, ever, from this repository.
- Apply-time issues (quotas, OIDC thumbprint, ALB controller install,
  External Secrets setup) are documented as planned work, not proven.
- The README separates implemented / tested locally / planned honestly.
