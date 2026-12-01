"""Tests for the per-run failure collector: durable, isolated, redacted, capped."""

from __future__ import annotations

import json
import logging
from pathlib import Path

from src.utils import run_failures as rf


def test_failures_of_the_run_are_written_as_they_happen(tmp_path: Path):
    path = tmp_path / "failures.jsonl"
    with rf.collect_failures("run-a", path):
        rf.record_failure("run-a", "build_features", "refused", "Gate 1 did not pass")
        # still inside the block: the first entry is already on disk (crash safety)
        assert len(rf.read_failures(path)) == 1
        rf.record_failure("run-a", "train_models", "failed", "ModelError: boom")
    entries = rf.read_failures(path)
    assert [(e["tool"], e["kind"], e["reason"]) for e in entries] == [
        ("build_features", "refused", "Gate 1 did not pass"),
        ("train_models", "failed", "ModelError: boom"),
    ]
    assert all(e["time"] for e in entries)


def test_another_runs_failures_are_ignored(tmp_path: Path):
    path = tmp_path / "failures.jsonl"
    with rf.collect_failures("run-a", path):
        rf.record_failure("run-b", "train_models", "failed", "belongs to run b")
        rf.record_failure("run-a", "train_models", "failed", "belongs to run a")
    assert [e["reason"] for e in rf.read_failures(path)] == ["belongs to run a"]


def test_two_runs_collect_into_their_own_files(tmp_path: Path):
    with (
        rf.collect_failures("a", tmp_path / "a.jsonl"),
        rf.collect_failures("b", tmp_path / "b.jsonl"),
    ):
        rf.record_failure("a", "t", "failed", "for a")
        rf.record_failure("b", "t", "failed", "for b")
    assert [e["reason"] for e in rf.read_failures(tmp_path / "a.jsonl")] == ["for a"]
    assert [e["reason"] for e in rf.read_failures(tmp_path / "b.jsonl")] == ["for b"]


def test_the_handler_is_removed_even_if_the_block_raises(tmp_path: Path):
    before = list(rf.failure_logger.handlers)
    try:
        with rf.collect_failures("run-a", tmp_path / "f.jsonl"):
            raise RuntimeError("stop")
    except RuntimeError:
        pass
    assert rf.failure_logger.handlers == before
    rf.record_failure("run-a", "t", "failed", "after the run")  # nobody collects it
    assert not (tmp_path / "f.jsonl").exists()


def test_failures_are_still_logged_for_the_console(tmp_path: Path, caplog):
    with caplog.at_level(logging.WARNING, logger=rf.FAILURE_LOGGER):
        rf.record_failure("run-a", "build_features", "refused", "the reason")
    assert "build_features refused in run run-a: the reason" in caplog.text


def test_failures_are_collected_whatever_the_root_log_level(tmp_path: Path):
    root = logging.getLogger()
    old = root.level
    root.setLevel(logging.CRITICAL)
    try:
        with rf.collect_failures("run-a", tmp_path / "f.jsonl"):
            rf.record_failure("run-a", "t", "failed", "still collected")
    finally:
        root.setLevel(old)
    assert len(rf.read_failures(tmp_path / "f.jsonl")) == 1


def test_secrets_are_redacted_and_long_reasons_truncated(tmp_path: Path):
    path = tmp_path / "f.jsonl"
    with rf.collect_failures("run-a", path, secrets=["hunter2-secret"]):
        rf.record_failure("run-a", "t", "failed", "key hunter2-secret and sk-abcdefghijklmnop")
        rf.record_failure("run-a", "t", "failed", "x" * 5000)
    first, second = rf.read_failures(path)
    assert "hunter2-secret" not in first["reason"] and "sk-abcdefghijklmnop" not in first["reason"]
    assert len(second["reason"]) == rf.MAX_REASON_CHARS


def test_the_number_of_entries_is_capped(tmp_path: Path):
    path = tmp_path / "f.jsonl"
    with rf.collect_failures("run-a", path) as handler:
        for i in range(rf.MAX_ENTRIES + 5):
            rf.record_failure("run-a", "t", "failed", f"reason {i}")
    assert len(rf.read_failures(path)) == rf.MAX_ENTRIES and handler.dropped == 5


def test_a_half_written_last_line_is_skipped(tmp_path: Path):
    path = tmp_path / "f.jsonl"
    path.write_text(json.dumps({"reason": "ok"}) + '\n{"reason": "cut off', encoding="utf-8")
    assert rf.read_failures(path) == [{"reason": "ok"}]
    assert rf.read_failures(tmp_path / "missing.jsonl") == []


def test_other_log_records_are_not_collected(tmp_path: Path):
    path = tmp_path / "f.jsonl"
    with rf.collect_failures("run-a", path):
        rf.failure_logger.warning("plain warning without fields")
    assert rf.read_failures(path) == []
