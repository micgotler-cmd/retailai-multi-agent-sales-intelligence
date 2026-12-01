"""`flow.log`: one log file per Flow run (P-10).

While a Flow runs, a file handler is attached to the root logger, so every line from the Flow,
the crews and the tools (their logger names say which) goes to `<run folder>/flow.log`. Each
line also carries the stage the Flow was in (`ingestion`, `crew1`, `gate1`, `crew2`, `gate2`,
`finish`). The handler is removed when the run ends, so a later run, or anything else in the
process, never writes into this file; the Flow runs one run at a time per process, like the
LLM budget hook. Every line is redacted (known secrets and key-shaped text). Standalone
crew commands keep their own `crew1.log` and `crew2.log` (see `setup_logging`).
"""

from __future__ import annotations

import logging
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from pathlib import Path

from src.utils.logging_setup import RedactingFormatter

FLOW_LOG = "flow.log"
LOG_FORMAT = "%(asctime)s %(levelname)s [%(stage)s] %(name)s: %(message)s"
NO_STAGE = "-"


class StageHandler(logging.FileHandler):
    """A file handler that stamps each record with the Flow's current stage."""

    def __init__(self, path: Path, secrets: Iterable[str] = ()) -> None:
        super().__init__(path, encoding="utf-8")
        self.stage = NO_STAGE
        self.setFormatter(RedactingFormatter(LOG_FORMAT, secrets))

    def emit(self, record: logging.LogRecord) -> None:
        record.stage = self.stage
        super().emit(record)


@contextmanager
def flow_log(
    run_dir: Path, level: str | int = "INFO", secrets: Iterable[str] = ()
) -> Iterator[StageHandler]:
    """Write this run's log lines to flow.log while the block runs; remove the handler after."""
    handler = StageHandler(Path(run_dir) / FLOW_LOG, secrets)
    handler.setLevel(level)
    root = logging.getLogger()
    old_level = root.level
    root.addHandler(handler)
    if old_level == logging.NOTSET or old_level > handler.level:
        root.setLevel(handler.level)  # let this run's records reach the file
    try:
        yield handler
    finally:
        root.removeHandler(handler)
        root.setLevel(old_level)
        handler.close()
