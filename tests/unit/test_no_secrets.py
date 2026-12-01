"""Secrets scan (spec s10A test 6, testing-strategy "Secrets"): no API key in the repository,
in the logs or reports of a run, or in any local run folder.

The tests directory holds deliberately fake keys for the redaction tests; they must start with
one of the known fake prefixes, so a real key pasted there is still found."""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

import pytest

from src.utils.config import read_env, secret_values

KEY_SHAPE = re.compile(r"sk-[A-Za-z0-9_\-]{8,}")
FAKE_PREFIXES = ("sk-abc", "sk-fake", "sk-test")
MAX_BYTES = 5_000_000
ROOT = Path(__file__).resolve().parents[2]


def tracked_files() -> list[Path]:
    try:
        out = subprocess.run(
            ["git", "ls-files", "-z"], cwd=ROOT, capture_output=True, check=True, timeout=30
        ).stdout
    except (OSError, subprocess.SubprocessError):
        pytest.skip("git is not available")
    names = [n for n in out.decode().split("\0") if n]
    return [ROOT / n for n in names if (ROOT / n).is_file()]


def read(path: Path) -> bytes:
    return path.read_bytes() if path.stat().st_size <= MAX_BYTES else b""


def test_no_key_shaped_string_in_tracked_files_except_known_fakes():
    found = {}
    for path in tracked_files():
        for match in KEY_SHAPE.findall(read(path).decode("utf-8", errors="ignore")):
            found.setdefault(path.relative_to(ROOT).as_posix(), set()).add(match)
    for name, keys in found.items():
        assert name.startswith("tests/"), f"{name} holds a key-shaped string"
        assert all(k.startswith(FAKE_PREFIXES) for k in keys), f"{name} holds a non-fake key"


def test_the_real_key_is_in_no_tracked_file():
    secrets = secret_values(read_env())
    if not secrets:
        pytest.skip("no OPENAI_API_KEY in the environment or .env")
    for path in tracked_files():
        data = read(path)
        assert not any(s.encode() in data for s in secrets), f"{path.name} holds the real key"


def test_env_file_is_ignored_and_not_tracked():
    names = {p.relative_to(ROOT).as_posix() for p in tracked_files()}
    assert ".env" not in names and ".env.example" in names
    assert not any(n.endswith((".joblib", ".pkl")) or n.startswith("data/raw/") for n in names)
    ignored = subprocess.run(
        ["git", "check-ignore", ".env"], check=False, cwd=ROOT, capture_output=True
    )
    assert ignored.returncode == 0


def test_no_key_in_any_local_run_folder_or_log():
    runs = ROOT / "artifacts"
    if not runs.is_dir():
        pytest.skip("no artifacts folder on this machine")
    secrets = secret_values(read_env())
    for path in runs.rglob("*"):
        if path.is_file():
            data = read(path)
            assert not KEY_SHAPE.search(data.decode("utf-8", errors="ignore")), path.name
            assert not any(s.encode() in data for s in secrets), f"{path.name} holds the key"
