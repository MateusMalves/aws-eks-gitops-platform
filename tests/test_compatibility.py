from scripts.check_compatibility import check


def test_app_infra_compatibility():
    assert check() == []
