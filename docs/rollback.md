# Rollback runbook

Rollback is a Git operation: Argo CD syncs `k8s/overlays/prod`, so the
deployed version is whatever the overlay's image tag says.

## Identify a bad version

Roll back when, after a deploy, any of these hold for >5 minutes and
correlate with the rollout: `/readyz` failing on new pods, 5xx rate or
p95 latency sharply above the pre-deploy baseline in `/metrics`, pods in
CrashLoopBackOff, or error logs spiking with the new image tag.

```bash
kubectl -n app get pods -w
kubectl -n app logs deploy/api --tail=200
kubectl -n argocd get application api-prod
```

## Roll back

```bash
# Find the last known-good tag commit
git log --oneline -- k8s/overlays/prod/kustomization.yaml

# Revert the tag-bump commit (preferred: keeps history honest)
git revert <bad-tag-bump-commit>
git push
```

Argo CD (automated sync, prune + selfHeal) rolls the Deployment back to
the previous immutable ECR tag. Emergency alternative while Git is
unavailable: `kubectl -n app rollout undo deployment/api` — but Argo CD
selfHeal will fight manual changes, so follow up with the Git revert
immediately.

## Verify recovery

- `kubectl -n app rollout status deployment/api` completes.
- `/healthz` and `/readyz` return 200 on the rolled-back pods.
- 5xx rate / latency return to baseline; error log spike stops.
- Argo CD application is Synced + Healthy on the reverted commit.

## Incompatible schema changes

An image rollback does **not** roll back the database. Rules that keep
rollback possible:

- Migrations are expand-first: add columns/tables, deploy code that
  tolerates both shapes, backfill, and only contract (drop/rename) in a
  later release once the old version is gone.
- Never ship a migration the previous image cannot run against in the
  same release as the code that needs it.
- If a bad release already applied a destructive migration, rollback
  means restore-from-backup or a forward-fix migration — decide based on
  data loss, and treat it as an incident, not a routine rollback.
- Alembic downgrade scripts exist for local/dev use; running them against
  production data is a deliberate, reviewed operation, not part of the
  automatic rollback path.
