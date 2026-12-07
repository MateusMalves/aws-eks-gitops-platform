"""Manifest invariants, enforced in the test suite as well as CI."""

from scripts.validate_manifests import load_documents, validate


def test_manifests_are_structurally_sound():
    assert validate(load_documents()) == []


def test_argocd_sync_wave_ordering():
    docs = load_documents()
    waves = {}
    for doc in docs:
        ann = doc.get("metadata", {}).get("annotations", {})
        if "argocd.argoproj.io/sync-wave" in ann:
            waves[(doc["kind"], doc["metadata"]["name"])] = int(ann["argocd.argoproj.io/sync-wave"])
        assert ann.get("argocd.argoproj.io/hook") != "PreSync"
    assert waves[("Namespace", "app")] < waves[("ServiceAccount", "api")]
    assert waves[("ConfigMap", "api-config")] < waves[("ExternalSecret", "api-secrets")]
    assert waves[("ExternalSecret", "api-secrets")] < waves[("Job", "api-migrate")]
    assert waves[("Job", "api-migrate")] < waves[("Deployment", "api")]
