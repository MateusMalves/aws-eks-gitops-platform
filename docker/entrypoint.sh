#!/bin/sh
# Migrations are NOT run by API replicas by default: with 2+ replicas
# every pod racing `alembic upgrade head` is a correctness hazard.
# In Kubernetes a dedicated Job (k8s/base/migration-job.yaml, Argo CD
# PreSync hook) runs migrations once before the Deployment syncs.
# RUN_MIGRATIONS=1 exists only for single-instance local Compose.
set -eu
if [ "${RUN_MIGRATIONS:-0}" = "1" ]; then
  alembic upgrade head
fi
exec uvicorn app.main:app --host 0.0.0.0 --port 8000
