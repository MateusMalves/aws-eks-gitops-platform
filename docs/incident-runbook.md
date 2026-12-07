# Incident runbook

First moves for any incident: `kubectl -n app get pods`,
`kubectl -n argocd get application api-prod`, check `/metrics` error rate
and the JSON logs (filter by `request_id` when a user reports one).

## Pod in CrashLoopBackOff

```bash
kubectl -n app describe pod <pod>        # events: probe, image, OOM
kubectl -n app logs <pod> --previous     # last crash output
```

Common causes: invalid configuration (startup now fails fast with a clear
message), migration failure in the entrypoint, OOMKill (raise memory
limit), missing Secret keys. Fix forward via Git; Argo CD syncs.

## RDS connection failures

Symptoms: `/readyz` 503 with `database: error`, pods leave endpoints,
`/healthz` still 200. Check RDS instance status/events in the console,
security group rules (EKS cluster SG -> 5432), parameter group
`rds.force_ssl` vs client TLS settings, and connection count vs
`max_connections`. The app pool uses `pool_pre_ping`, so recovery is
automatic once RDS accepts connections again.

## Redis unavailable

Symptoms: `/readyz` 200 `degraded`, cache hit rate drops to zero in
`/metrics`, latency rises, no 5xx from cache. This is by design. Check
ElastiCache node status and AUTH token rotation mismatch; no emergency
action needed unless latency threatens SLOs.

## HPA not scaling

```bash
kubectl -n app describe hpa api   # metrics source, current vs target
kubectl top pods -n app           # metrics-server healthy?
```

Check metrics-server is installed (pinned component:
`platform/metrics-server/`, chart 3.14.0; prefer the EKS add-on), resource requests are set (they are:
100m CPU), and the load actually exceeds 70% of request. Scale-down is
deliberately slow (120s stabilization).

## Ingress without provisioning

No ALB appears: check the AWS Load Balancer Controller is installed
(`platform/README.md`), its IRSA role has the controller IAM policy,
subnets carry `kubernetes.io/role/elb` tags, and controller logs in
`kube-system`. Certificate annotation missing means HTTP-only, not a
provisioning failure.

## Argo CD sync failure

```bash
kubectl -n argocd describe application api-prod
argocd app diff api-prod   # if the CLI is available
```

Common causes: invalid manifests (CI kubeconform should have caught it),
image tag that does not exist in ECR, RBAC/namespace permissions, or a
manual cluster edit fighting selfHeal, or a wave stuck unhealthy
(e.g. migration Job wave 5 failing because `api-secrets` has not
synced yet on first install — External Secrets wave 0 only orders
applying the ExternalSecret; ESO syncs the Secret asynchronously,
so check `kubectl -n app get externalsecret,secret api-secrets`
and retry the sync once it exists). Fix in Git, never by editing the
cluster; use `argocd app sync api-prod` only to retry after the fix.
