"""Workflow hygiene: no expression interpolation inside run: scripts.

Interpolating inputs/vars directly into a run: block is the classic
GitHub Actions script-injection hole; values must enter via env: and be
validated before use.
"""

import pathlib
import re

import yaml

ROOT = pathlib.Path(__file__).resolve().parent.parent


def _run_scripts(path: pathlib.Path) -> list[str]:
    workflow = yaml.safe_load(path.read_text())
    scripts = []
    for job in workflow["jobs"].values():
        for step in job.get("steps", []):
            if "run" in step:
                scripts.append(step["run"])
    return scripts


def test_no_expression_interpolation_in_run_scripts():
    for path in sorted((ROOT / ".github/workflows").glob("*.yml")):
        for script in _run_scripts(path):
            assert "${{" not in script, f"{path.name}: interpolation in run: {script!r}"


def test_publish_validates_tag_before_docker():
    text = (ROOT / ".github/workflows/publish.yml").read_text()
    assert text.index("Validate tag and repository") < text.index("docker build")
    assert "IMAGE_TAG: ${{ inputs.tag }}" in text
    # Restrictive Docker-tag regex present in the validation step.
    assert re.search(r"\^\[A-Za-z0-9\]\[A-Za-z0-9_\.-\]\{0,127\}\$", text)
