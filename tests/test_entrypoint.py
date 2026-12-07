"""Entrypoint migration gating: replicas must not migrate by default."""

import os
import pathlib
import stat
import subprocess

ROOT = pathlib.Path(__file__).resolve().parent.parent


def _run_entrypoint(tmp_path, env_extra):
    calls = tmp_path / "calls.log"
    for name in ("alembic", "uvicorn"):
        stub = tmp_path / name
        stub.write_text(f'#!/bin/sh\necho "{name} $@" >> "{calls}"\n')
        stub.chmod(stub.stat().st_mode | stat.S_IEXEC)
    env = {**os.environ, "PATH": f"{tmp_path}:{os.environ['PATH']}", **env_extra}
    subprocess.run(
        ["sh", str(ROOT / "docker/entrypoint.sh")],
        check=True,
        env=env,
        capture_output=True,
        text=True,
    )
    return calls.read_text().splitlines()


def test_entrypoint_skips_migrations_by_default(tmp_path):
    lines = _run_entrypoint(tmp_path, {})
    assert not any(line.startswith("alembic") for line in lines)
    assert lines[-1].startswith("uvicorn app.main:app")


def test_entrypoint_migrates_only_when_explicitly_enabled(tmp_path):
    lines = _run_entrypoint(tmp_path, {"RUN_MIGRATIONS": "1"})
    assert lines[0] == "alembic upgrade head"
    assert lines[-1].startswith("uvicorn app.main:app")
