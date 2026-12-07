# Operational decisions

- **HPA (2-6 replicas, 70% CPU) + PDB (minAvailable 1):** the API is
  stateless, so horizontal scaling is the capacity lever; the PDB keeps
  at least one pod serving during voluntary disruptions (node drains,
  cluster upgrades) while maxUnavailable 0 in the Deployment strategy
  keeps rollouts zero-downtime. Trade-off: two replicas minimum costs
  more than one; availability during deploys is worth it.
- **Redis cache-aside, not read-through/write-through:** the app owns the
  fallback logic, so Redis failure is a latency event, not an outage.
  Corrupted entries are invalidated and re-read from PostgreSQL. TTL 60s
  bounds staleness; there is no write path that must invalidate because
  items are immutable in this API.
- **Liveness vs readiness split:** `/healthz` checks nothing external, so
  dependency outages never restart-loop pods. `/readyz` requires
  PostgreSQL (hard dependency) and merely reports Redis as degraded.
  Conflating the two is how a cache blip becomes a full outage.
- **IRSA over node credentials:** blast radius of a compromised pod is
  one scoped role (own SSM path), not everything the node can do. The
  trust policy pins namespace + ServiceAccount.
- **Private subnets for nodes/RDS/Redis:** only the ALB is
  internet-facing. Cost: NAT gateway(s) for egress; one NAT is the demo
  trade-off, one per AZ is the production answer.
- **Cost/availability trade-offs kept explicit:** single NAT, single-node
  Redis (no automatic failover), `db.t4g.micro` single-AZ RDS, EKS
  public endpoint enabled for demo access. Each is a variable or a
  documented one-line change away from the production setting, and
  Checkov suppressions name them individually instead of hiding them.
- **Immutable image tags + GitOps:** the deployed version is a Git fact;
  rollback is a revert (see rollback.md). Mutable tags would make "what
  is running" unanswerable.
- **Expand-first migrations:** Alembic migrations must keep the previous
  image working (see rollback.md), because image rollback does not roll
  back the database.
