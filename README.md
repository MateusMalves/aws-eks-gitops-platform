# aws-eks-gitops-platform

Production-style platform for a Python API on AWS EKS: Terraform modules
(VPC, EKS, RDS PostgreSQL, ElastiCache Redis, ECR, IRSA), Kubernetes
manifests with Kustomize overlays, Argo CD GitOps, and a small FastAPI
service with health/readiness probes, PostgreSQL persistence and Redis
cache-aside reads.

> **Nothing in this repository is deployed.** Applying the Terraform
> would create billable AWS resources, so the infrastructure is validated
> statically only (`terraform fmt` / `terraform validate`, no backend, no
> AWS credentials). See [ADR 0001](docs/adr/0001-no-deploy-static-validation.md).

## Architecture

```mermaid
flowchart TB
    user([Client]) --> alb[ALB Ingress<br/>public subnets]
    subgraph vpc[VPC 10.0.0.0/16]
        subgraph private[Private subnets, 2 AZs]
            subgraph eks[EKS cluster]
                pods[API pods<br/>FastAPI, HPA 2-6, PDB]
            end
            rds[(RDS PostgreSQL 16<br/>encrypted, backups)]
            redis[(ElastiCache Redis 7<br/>TLS + AUTH)]
        end
        nat[NAT gateway]
    end
    alb --> pods
    pods --> rds
    pods --> redis
    pods -. IRSA role .-> ssm[SSM parameters<br/>scoped to this app]
    ci[GitHub Actions CI] --> ecr[ECR<br/>immutable tags, scan on push]
    argocd[Argo CD] -->|sync k8s/overlays/prod| eks
    git[(This repo)] --> argocd
    ecr -. image pull .-> pods
```

## What is implemented / tested / planned

| Area | Implemented | Tested locally | Planned (needs a real account) |
|---|---|---|---|
| FastAPI service (`app/`) | health/readiness, items CRUD, cache-aside, structured config | 8 pytest tests, SQLite + fakeredis | Alembic migrations (demo uses `create_all`) |
| Terraform modules | VPC public/private, EKS + node group, RDS, ElastiCache, ECR, IRSA | `fmt -check`, `validate` with `-backend=false` | `plan`/`apply`, remote state backend, OIDC thumbprint from the real cluster |
| Kubernetes manifests | Deployment, Service, Ingress, HPA, PDB, NetworkPolicy, ConfigMap, Secret shape, Kustomize base + prod overlay | YAML parse + structural invariants (`scripts/validate_manifests.py`, also a pytest test) | `kubectl apply --dry-run=server`, ALB controller, cert-manager |
| GitOps | Argo CD `Application` with prune/selfHeal | YAML structure only | Installing Argo CD, image updater |
| Secrets | Placeholder Secret shape, IRSA role scoped to SSM | Test asserts no real-looking secret values committed | External Secrets Operator syncing from Secrets Manager |
| CI | lint, format, tests, manifest validation, terraform fmt/validate, Docker build | Same commands run locally (except Docker build, no Docker here) | ECR push + tag bump on merge to main |

## Design decisions

- **Private by default.** Nodes, RDS and Redis live in private subnets;
  only the ALB is internet-facing. Database and cache security groups
  accept traffic only from the EKS cluster security group.
- **IRSA, not node credentials.** The pod runs under its own ServiceAccount
  bound to a dedicated IAM role (see [ADR 0002](docs/adr/0002-irsa-and-gitops.md)).
- **Probes mean different things.** `/healthz` is liveness (no dependency
  checks, so a Redis outage never restart-loops pods); `/readyz` checks
  PostgreSQL and Redis and gates Service endpoints.
- **Cache is an optimization.** Redis failures degrade reads to the
  database instead of failing requests.
- **Cost trade-offs are explicit.** One NAT gateway, single-node Redis and
  `db.t4g.micro` are demo choices, documented in the modules; production
  would use NAT per AZ, Redis failover with a replica, and Multi-AZ RDS.
- **Immutable images.** ECR tags are immutable with scan-on-push and a
  lifecycle policy; the Kustomize overlay pins the released tag, so
  rollback is a Git revert.

## Run it locally

With Docker Compose (API + PostgreSQL + Redis):

```bash
docker compose up --build
curl localhost:8000/healthz
curl -X POST localhost:8000/items -H 'content-type: application/json' \
  -d '{"name": "widget", "description": "demo"}'
curl localhost:8000/items/1
```

Without Docker (tests use SQLite + fakeredis):

```bash
python -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
.venv/bin/python -m pytest -q
.venv/bin/python scripts/validate_manifests.py
```

Validate the infrastructure code (no AWS account needed):

```bash
terraform fmt -check -recursive terraform
cd terraform/envs/prod
terraform init -backend=false
terraform validate
```

## Repository layout

```
app/                  FastAPI service (config, db, cache, main)
tests/                API tests + manifest invariant tests
terraform/modules/    vpc, eks, rds, elasticache, ecr
terraform/envs/prod/  composition root (validated, never applied)
k8s/base/             namespace, deployment, service, ingress, HPA, PDB,
                      NetworkPolicy, ConfigMap, ServiceAccount
k8s/overlays/prod/    ECR image + IRSA annotation patches
gitops/               Argo CD Application
docs/adr/             architecture decision records
scripts/              manifest structural validation
```

## Limitations

- Never applied to AWS: quotas, the real OIDC thumbprint, ALB controller
  and External Secrets installation are unproven.
- The EKS public API endpoint is enabled for demo convenience; production
  would restrict `public_access_cidrs` or go private-only.
- Schema management is `create_all`, fine for a demo, not for production.
- The NetworkPolicy models ALB ingress as the `kube-system` namespace;
  a real cluster would scope it to the ALB security group via the CNI.
