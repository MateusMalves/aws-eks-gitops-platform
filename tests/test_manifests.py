"""Manifest invariants, enforced in the test suite as well as CI."""

from scripts.validate_manifests import load_documents, validate


def test_manifests_are_structurally_sound():
    assert validate(load_documents()) == []
