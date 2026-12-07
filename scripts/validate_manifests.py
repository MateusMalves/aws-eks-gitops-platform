"""Structural validation of the Kubernetes manifests.

No cluster, no kubectl: this parses every YAML file and asserts the
invariants a reviewer would check by hand (probes, resources, security
context, PDB/HPA/NetworkPolicy present, no plaintext secret values).
CI runs the same checks; kubeconform can be added where available.
"""

from __future__ import annotations

import pathlib
import sys

import yaml

ROOT = pathlib.Path(__file__).resolve().parent.parent
MANIFEST_DIRS = [ROOT / "k8s", ROOT / "gitops"]
# External Secrets definitions live in platform/ (prepared, need ESO
# CRDs), but their sync-wave ordering vs the migration Job is part of
# the deployment contract, so validate them too.
EXTRA_MANIFESTS = [
    ROOT / "platform/external-secrets/cluster-secret-store.yaml",
    ROOT / "platform/external-secrets/external-secret.yaml",
]


def load_documents() -> list[dict]:
    documents = []
    for directory in MANIFEST_DIRS:
        for path in sorted(directory.rglob("*.yaml")):
            for doc in yaml.safe_load_all(path.read_text()):
                if doc:
                    doc["_path"] = str(path.relative_to(ROOT))
                    documents.append(doc)
    for path in EXTRA_MANIFESTS:
        for doc in yaml.safe_load_all(path.read_text()):
            if doc:
                doc["_path"] = str(path.relative_to(ROOT))
                documents.append(doc)
    return documents


def find(documents: list[dict], kind: str, name: str) -> dict:
    for doc in documents:
        if doc.get("kind") == kind and doc.get("metadata", {}).get("name") == name:
            return doc
    raise AssertionError(f"{kind}/{name} not found")


def validate(documents: list[dict]) -> list[str]:
    errors: list[str] = []

    deployment = find(documents, "Deployment", "api")
    container = deployment["spec"]["template"]["spec"]["containers"][0]
    if container["livenessProbe"]["httpGet"]["path"] != "/healthz":
        errors.append("liveness probe must hit /healthz")
    if container["readinessProbe"]["httpGet"]["path"] != "/readyz":
        errors.append("readiness probe must hit /readyz")
    resources = container.get("resources", {})
    if not resources.get("requests") or not resources.get("limits"):
        errors.append("container must set resource requests and limits")
    security = container.get("securityContext", {})
    if security.get("allowPrivilegeEscalation") is not False:
        errors.append("allowPrivilegeEscalation must be false")
    if security.get("readOnlyRootFilesystem") is not True:
        errors.append("readOnlyRootFilesystem must be true")

    # Migrations run once in a Sync-phase Job, never in API replicas.
    env = {e["name"]: e.get("value") for e in container.get("env", [])}
    if env.get("RUN_MIGRATIONS") != "0":
        errors.append("Deployment must set RUN_MIGRATIONS=0 (Job migrates)")
    secret_refs = [e["secretRef"] for e in container.get("envFrom", []) if "secretRef" in e]
    if not secret_refs or secret_refs[0].get("optional") is not False:
        errors.append("api-secrets secretRef must be explicitly non-optional")
    try:
        job = find(documents, "Job", "api-migrate")
        job_container = job["spec"]["template"]["spec"]["containers"][0]
        if job_container.get("command") != ["alembic", "upgrade", "head"]:
            errors.append("migration Job must run only alembic upgrade head")
        annotations = job["metadata"].get("annotations", {})
        if annotations.get("argocd.argoproj.io/hook") != "Sync":
            errors.append(
                "migration Job must be an Argo CD Sync hook (PreSync runs "
                "before its Namespace/SA/ConfigMap/Secret dependencies exist)"
            )
        if job_container["image"] != container["image"]:
            errors.append("migration Job image must match Deployment image")
    except AssertionError as exc:
        errors.append(str(exc))

    for kind in (
        "Service",
        "Ingress",
        "HorizontalPodAutoscaler",
        "PodDisruptionBudget",
        "NetworkPolicy",
        "ServiceAccount",
    ):
        try:
            find(documents, kind, "api")
        except AssertionError as exc:
            errors.append(str(exc))

    # Argo CD sync-wave ordering: dependencies < External Secrets <
    # migration Job < Deployment. No PreSync anywhere: PreSync hooks
    # run before the normal sync phase that creates their deps.
    def wave(kind: str, name: str) -> int | None:
        try:
            doc = find(documents, kind, name)
        except AssertionError as exc:
            errors.append(str(exc))
            return None
        raw = doc["metadata"].get("annotations", {}).get("argocd.argoproj.io/sync-wave")
        if raw is None:
            errors.append(f"{kind}/{name} missing argocd sync-wave annotation")
            return None
        try:
            return int(raw)
        except (TypeError, ValueError):
            errors.append(f"{kind}/{name} sync-wave {raw!r} is not an integer")
            return None

    waves = {
        "namespace": wave("Namespace", "app"),
        "serviceaccount": wave("ServiceAccount", "api"),
        "configmap": wave("ConfigMap", "api-config"),
        "secretstore": wave("ClusterSecretStore", "aws-secrets-manager"),
        "externalsecret": wave("ExternalSecret", "api-secrets"),
        "migration": wave("Job", "api-migrate"),
        "deployment": wave("Deployment", "api"),
    }
    if all(v is not None for v in waves.values()):
        deps = [waves["namespace"], waves["serviceaccount"], waves["configmap"]]
        if not max(deps) < waves["secretstore"] == waves["externalsecret"]:
            errors.append("External Secrets wave must follow namespace/SA/ConfigMap")
        if not waves["externalsecret"] < waves["migration"]:
            errors.append("migration Job wave must follow External Secrets wave")
        if not waves["migration"] < waves["deployment"]:
            errors.append("Deployment wave must follow migration Job wave")
    for doc in documents:
        hook = doc.get("metadata", {}).get("annotations", {}).get("argocd.argoproj.io/hook")
        if hook == "PreSync":
            errors.append(
                f"{doc.get('kind')}/{doc['metadata'].get('name')} uses PreSync; "
                "dependencies are created in the Sync phase"
            )

    for doc in documents:
        if doc.get("kind") == "Secret":
            for key, value in (doc.get("stringData") or {}).items():
                if "REPLACE_ME" not in str(value):
                    errors.append(f"Secret {key} looks like a real value; never commit secrets")

    return errors


def main() -> int:
    documents = load_documents()
    errors = validate(documents)
    if errors:
        for error in errors:
            print(f"ERROR: {error}")
        return 1
    print(f"OK: {len(documents)} documents validated")
    return 0


if __name__ == "__main__":
    sys.exit(main())
