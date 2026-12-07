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


def load_documents() -> list[dict]:
    documents = []
    for directory in MANIFEST_DIRS:
        for path in sorted(directory.rglob("*.yaml")):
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

    # Migrations run once in a PreSync Job, never in API replicas.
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
        if annotations.get("argocd.argoproj.io/hook") != "PreSync":
            errors.append("migration Job must be an Argo CD PreSync hook")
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
