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
| FastAPI service (`app/`) | health/readiness (PG-gated, Redis degradable), items CRUD, cache-aside with corrupted-entry invalidation, pagination, uniform errors, idempotent create, config validation | 35 pytest tests, SQLite + fakeredis, incl. failure/degradation and concurrency | — |
| Schema | Alembic migrations (`migrations/`); replicas never migrate (`RUN_MIGRATIONS=0`), a Sync-hook Job at sync-wave 5 runs `upgrade head` once, after namespace/SA/ConfigMap (waves -10/-5) and External Secrets (wave 0), before the Deployment (wave 10) — not PreSync, which would run before those dependencies are created; Compose opts in with `RUN_MIGRATIONS=1` | Migration cycle on SQLite; entrypoint gating tests; Job in kustomize/kubeconform render | Running the Job in a real cluster |
| Observability | JSON logs with request-id, Prometheus `/metrics` (requests, latency, cache hit/miss, DB pool), OpenTelemetry tracing (no-op without OTLP endpoint) | Metrics/error-format tests; tracing disabled-path test | Collector + dashboards/alerts in a real cluster |
| Terraform modules | VPC public/private + flow logs, EKS 1.36 + node group + secrets encryption, RDS (IAM auth, SSL forced, log exports), ElastiCache, ECR KMS, IRSA | `fmt -check`, `validate` with `-backend=false`, Checkov 186 passed / 0 failed / 8 justified skips | `plan`/`apply`, remote state activation (`backend.tf.example`), OIDC thumbprint from the real cluster |
| Kubernetes manifests | Deployment, Service, Ingress, HPA, PDB, NetworkPolicy, ConfigMap, Secret shape, Kustomize base + prod overlay | YAML invariants + `kustomize build` + kubeconform strict (k8s 1.36 schemas) in CI | `kubectl apply --dry-run=server` against a real cluster |
| Platform add-ons | Pinned Helm values for ALB controller 3.7.1, Argo CD 10.20.4, External Secrets 2.15.0, Metrics Server 3.14.0 (`platform/`); HPA depends on Metrics Server | Version pins read from upstream indexes; values YAML parses | Installing them (needs a cluster + IRSA roles); autoscaling not validated in a real cluster |
| GitOps | Argo CD `Application` with prune/selfHeal, sync-wave ordering (deps -10/-5, External Secrets 0, migration Job 5, Deployment 10, Ingress/HPA/PDB 15), rollback runbook | YAML structure + wave-ordering validator + compatibility checks | Installing Argo CD, image updater; ordering not validated on a real cluster/Argo CD |
| Secrets | Placeholder Secret shape; `ClusterSecretStore` + `ExternalSecret` definitions; ESO IRSA role in Terraform scoped to the one app secret; Deployment secretRef non-optional | YAML structure; Checkov on the scoped policy; no real-looking secret values committed (test) | Installing ESO and the first real sync from Secrets Manager |
| CI | SHA-pinned actions; lint, format, tests, manifest validation, compatibility, terraform fmt/validate, pip-audit, gitleaks, Checkov (pip-pinned `checkov==3.4.14`, same as local: `checkov -d terraform --framework terraform --quiet --compact`, 186/0/8), Docker build + Trivy image scan (pinned checksum-verified binary) | Same commands locally except Docker/Trivy/gitleaks (CI-only here) | — |
| Image publishing | Guarded manual workflow: OIDC -> ECR, scan, immutable tag, overlay bump; tag/repository enter via env and are regex-validated before Docker/Python (no run: interpolation) | YAML structure; guard prevents accidental runs | First real publish (needs AWS role + repo variables) |

More detail: [architecture diagrams](docs/architecture-diagrams.md),
[operational decisions](docs/operational-decisions.md),
[incident runbook](docs/incident-runbook.md),
[rollback](docs/rollback.md),
[NetworkPolicy limits](docs/networkpolicy.md),
[state & credentials](docs/terraform-state-and-credentials.md),
[upgrade policy](docs/upgrade-policy.md).

## Design decisions

- **Private by default.** Nodes, RDS and Redis live in private subnets;
  only the ALB is internet-facing. Database and cache security groups
  accept traffic only from the EKS cluster security group.
- **IRSA, not node credentials.** The pod runs under its own ServiceAccount
  bound to a dedicated IAM role (see [ADR 0002](docs/adr/0002-irsa-and-gitops.md)).
- **Probes mean different things.** `/healthz` is liveness (no dependency
  checks, so a Redis outage never restart-loops pods); `/readyz` requires
  PostgreSQL only and gates Service endpoints. Redis is reported in the
  readiness body as `degraded` when down, because cache-aside falls back
  to the database — a cache outage must not drain every pod.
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
- The NetworkPolicy allows ALB ingress from the public-subnet CIDRs
  (where the ALB ENIs live) and egress VPC-wide on 5432/6379; subnet
  granularity and CNI enforcement limits are stated in
  docs/networkpolicy.md, with Security Groups for Pods as end state.
