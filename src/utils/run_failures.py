"""Collect tool failure reasons of one run, for `crew2_report.json`.

Tools report every refusal or failure through `record_failure`, which logs it on one
dedicated logger. During a run, `collect_failures` attaches a handler that keeps only the
records of that run id and appends each one to a JSON-lines file in the run folder the moment
it happens, so the reasons survive a crash, a budget stop or a kill. Another run's records
(a different run id) are ignored, and the handler is always removed afterwards.

A reason is redacted like every log line (known secrets and key-shaped text), and both the
number and the length of the entries are capped.
"""

from __future__ import annotations

import json
import logging
import os
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

from src.utils.logging_setup import redact

FAILURE_LOGGER = "retailai.run_failures"
MAX_ENTRIES = 100
MAX_REASON_CHARS = 600

failure_logger = logging.getLogger(FAILURE_LOGGER)
failure_logger.setLevel(logging.WARNING)  # independent of the root level: never silently lost


def record_failure(run_id: str, tool: str, kind: str, reason: str) -> None:
    """Log one failure of a tool (`kind` is "refused" or "failed") for the given run."""
    failure_logger.warning(
        "%s %s in run %s: %s",
        tool,
        kind,
        run_id,
        reason,
        extra={"run_id": run_id, "tool": tool, "kind": kind, "reason": reason},
    )


class FailureCollector(logging.Handler):
    """Appends the failure records of one run id to a JSON-lines file, one line each."""

    def __init__(self, run_id: str, path: Path, secrets: Iterable[str] = ()) -> None:
        super().__init__(level=logging.WARNING)
        self.run_id = run_id
        self.path = Path(path)
        self.secrets = tuple(secrets)
        self.count = 0
        self.dropped = 0

    def emit(self, record: logging.LogRecord) -> None:
        if getattr(record, "run_id", None) != self.run_id or not hasattr(record, "reason"):
            return  # another run's record, or not a failure record
        if self.count >= MAX_ENTRIES:
            self.dropped += 1
            return
        entry = {
            "time": datetime.now(UTC).isoformat(timespec="seconds"),
            "tool": str(record.tool),
            "kind": str(record.kind),
            "reason": redact(str(record.reason), self.secrets)[:MAX_REASON_CHARS],
        }
        try:
            with open(self.path, "a", encoding="utf-8") as handle:
                handle.write(json.dumps(entry) + "\n")
                handle.flush()
                os.fsync(handle.fileno())
            self.count += 1
        except OSError:
            self.handleError(record)


@contextmanager
def collect_failures(
    run_id: str, path: Path, secrets: Iterable[str] = ()
) -> Iterator[FailureCollector]:
    """Collect this run's tool failures into `path` while the block runs."""
    handler = FailureCollector(run_id, path, secrets)
    failure_logger.addHandler(handler)
    try:
        yield handler
    finally:
        failure_logger.removeHandler(handler)
        handler.close()


def read_failures(path: Path) -> list[dict]:
    """The collected failures ([] if there are none). A half-written last line is skipped."""
    path = Path(path)
    if not path.is_file():
        return []
    entries = []
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            entry = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(entry, dict):
            entries.append(entry)
    return entries
