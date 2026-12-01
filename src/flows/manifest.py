"""The run manifest: what a run was made of, written once before the first LLM call (M-20).

`run_manifest.json` records the run id, the Python and library versions, the seeds, the
dataset version (SHA-256 fingerprints of the raw files), the scope file digest, the split
boundaries and forecast windows, the fixed model grids, the schema versions, the Flow's LLM
caps and the Git commit. It never holds data rows or secrets. It is written with exclusive
creation and then made read-only, so it cannot be overwritten (a second write raises).

A run that fails early still gets as much as could be collected: a missing raw file or an
unusable scope is recorded in the manifest instead of stopping it. Nothing here raises for
bad input and nothing calls a model.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import platform
import subprocess
from datetime import UTC, datetime
from importlib import metadata
from pathlib import Path

from src.data import validation
from src.data.contract import file_fingerprint
from src.data.scope import DataScope, ScopeError, load_scope
from src.ml import feature_spec as spec
from src.ml import models, train
from src.ml.windows import backtest_windows, final_test_window, future_window

logger = logging.getLogger(__name__)

MANIFEST_FILE = "run_manifest.json"
MANIFEST_SCHEMA_VERSION = "1.0.0"
LIBRARIES = ("crewai", "scikit-learn", "pandas", "numpy", "pydantic", "joblib")
GIT_TIMEOUT_SECONDS = 5


def _version(name: str) -> str | None:
    try:
        return metadata.version(name)
    except metadata.PackageNotFoundError:
        return None


def git_state(repo_dir: Path | None = None) -> dict:
    """The Git commit and whether the working tree has uncommitted changes.

    Both are None if Git is not available or this is not a repository; that never raises.
    """
    cwd = None if repo_dir is None else str(repo_dir)

    def run(*args: str) -> str | None:
        try:
            done = subprocess.run(
                ["git", *args],
                cwd=cwd,
                capture_output=True,
                text=True,
                timeout=GIT_TIMEOUT_SECONDS,
                check=True,
            )
        except (OSError, subprocess.SubprocessError):
            return None
        return done.stdout

    commit = run("rev-parse", "HEAD")
    status = run("status", "--porcelain")
    return {
        "commit": commit.strip() if commit and commit.strip() else None,
        "uncommitted_changes": None if status is None else bool(status.strip()),
    }


def _raw_files(raw_dir: Path, scope: DataScope | None) -> dict:
    if scope is None:
        return {"files": [], "note": "the scope could not be read, so the files are not listed"}
    try:
        names = list(validation.needed_files(scope).values())
    except ScopeError as exc:
        return {"files": [], "note": str(exc)}
    files = []
    for name in names:
        path = Path(raw_dir) / name
        try:
            files.append(file_fingerprint(path))
        except OSError as exc:
            files.append({"file": name, "error": f"not readable ({type(exc).__name__})"})
    return {"files": files}


def _scope_section(scope_path: Path) -> tuple[dict, DataScope | None]:
    try:
        raw = Path(scope_path).read_bytes()
    except OSError as exc:
        return {"error": f"scope file not readable ({type(exc).__name__})"}, None
    section: dict = {"file": Path(scope_path).name, "sha256": hashlib.sha256(raw).hexdigest()}
    try:
        scope = load_scope(Path(scope_path))
    except ScopeError as exc:
        section["error"] = str(exc)
        return section, None
    section.update(
        {
            "store_id": scope.store_id,
            "n_items": len(scope.item_ids),
            "horizon_days": scope.horizon_days,
            "sales_file": scope.sales_file,
            "demand_groups": {
                g: sum(1 for v in scope.items.values() if v == g) for g in ("high", "medium", "low")
            },
        }
    )
    return section, scope


def _windows(scope: DataScope | None) -> dict:
    if scope is None:
        return {}
    split = {name: [part.first_day, part.last_day] for name, part in scope.split.items()}
    windows = [*backtest_windows(scope), final_test_window(scope), future_window(scope)]
    return {
        "split_days": split,
        "forecast_windows": {
            w.name: {"origin_day": w.origin_day, "first_day": w.first_day, "last_day": w.last_day}
            for w in windows
        },
    }


def build_manifest(
    run_id: str,
    raw_dir: Path,
    scope_path: Path,
    max_calls: int,
    max_tokens: int,
    llm_model: str | None = None,
    repo_dir: Path | None = None,
) -> dict:
    """Collect the manifest content. Missing or unreadable inputs are recorded, not raised."""
    scope_section, scope = _scope_section(scope_path)
    return {
        "schema_version": MANIFEST_SCHEMA_VERSION,
        "run_id": run_id,
        "created_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "python": platform.python_version(),
        "platform": platform.platform(),
        "libraries": {name: _version(name) for name in LIBRARIES},
        "git": git_state(repo_dir),
        "seeds": {
            "models": models.SEED,
            "note": "the models use this seed; ETL, features, selection and gates are "
            "deterministic and use no random numbers",
        },
        "dataset": _raw_files(Path(raw_dir), scope),
        "scope": scope_section,
        **_windows(scope),
        "models": {
            "variants": list(models.VARIANTS),
            "grids": {variant: models.GRIDS[variant] for variant in models.VARIANTS},
            "selection_metric": train.SELECTION_METRIC,
        },
        "schemas": {
            "features": spec.SCHEMA_VERSION,
            "metrics": train.SCHEMA_VERSION,
            "feature_columns": spec.FEATURE_COLUMNS,
        },
        "llm": {
            "model": llm_model,
            "flow_max_calls": max_calls,
            "flow_max_tokens": max_tokens,
        },
    }


def write_manifest(run_dir: Path, manifest: dict) -> Path:
    """Write the manifest once. Raises FileExistsError if there already is one."""
    path = Path(run_dir) / MANIFEST_FILE
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
    descriptor = os.open(path, flags, 0o444)  # exclusive: never overwrites; read-only on disk
    with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
        handle.write(json.dumps(manifest, indent=2) + "\n")
    return path


def read_manifest(run_dir: Path) -> dict | None:
    """The run's manifest, or None if there is none or it cannot be read."""
    try:
        return json.loads((Path(run_dir) / MANIFEST_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
