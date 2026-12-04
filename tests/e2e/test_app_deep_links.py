"""Opening a page's address directly on a freshly started server (a deep link or a reload).

`AppTest` always starts at the entry script, so only a real server shows this: with a folder
called `pages` next to the entry script, Streamlit ran the page file itself on a direct visit,
skipping `streamlit_app.py` (and the setup it does), and every page failed with
`ModuleNotFoundError: No module named 'app'` until someone had opened the home page first.

Each case starts its own server (a warm server hides the fault), speaks the same WebSocket
protocol the browser does (`websockets` is a Streamlit dependency), and starts the server as a
developer does: the `streamlit` command, without PYTHONPATH. Only localhost is used.
"""

from __future__ import annotations

import asyncio
import os
import shutil
import socket
import subprocess
import sys
import time
import urllib.request
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import pytest
import websockets
from streamlit.proto.BackMsg_pb2 import BackMsg
from streamlit.proto.ForwardMsg_pb2 import ForwardMsg

from app import common

ROOT = Path(__file__).resolve().parents[2]
ENTRY = "app/streamlit_app.py"
PAGES = {
    "": "RetailAI: sales intelligence",
    "data_quality": "Data Quality",
    "eda": "Exploratory Data Analysis",
    "insights": "Business Insights",
    "forecast": "Forecast",
    "model_evaluation": "Model Evaluation",
    "pipeline": "Pipeline & architecture",
}


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


@contextmanager
def server(runs_dir: Path) -> Iterator[int]:
    """A fresh `streamlit run` on a free local port, reading the given runs folder."""
    folder = Path(sys.executable).parent
    # On Windows the command is streamlit.exe; without the suffix the test always skipped there.
    command = next(
        (folder / n for n in ("streamlit", "streamlit.exe") if (folder / n).exists()), None
    )
    if command is None:
        pytest.skip("the streamlit command is not next to this Python")
    port = free_port()
    env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
    env[common.RUNS_DIR_ENV] = str(runs_dir)
    process = subprocess.Popen(
        [str(command), "run", ENTRY, "--server.port", str(port), "--server.headless", "true"],
        cwd=ROOT,
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        deadline = time.monotonic() + 60
        while True:
            try:
                url = f"http://127.0.0.1:{port}/_stcore/health"
                if urllib.request.urlopen(url, timeout=1).status == 200:
                    break
            except OSError:
                pass
            assert process.poll() is None, "the server stopped during start-up"
            assert time.monotonic() < deadline, "the server did not become healthy"
            time.sleep(0.2)
        yield port
    finally:
        process.terminate()
        try:
            process.wait(timeout=15)
        except subprocess.TimeoutExpired:
            process.kill()


async def visit(port: int, path: str) -> tuple[list[str], list[str]]:
    """Open `/<path>` like a new browser tab does; return the page titles and exceptions."""
    uri = f"ws://127.0.0.1:{port}/_stcore/stream"
    async with websockets.connect(uri, subprotocols=["streamlit"], max_size=None) as ws:
        request = BackMsg()
        request.rerun_script.page_name = path
        request.rerun_script.context_info.url = f"http://127.0.0.1:{port}/{path}"
        await ws.send(request.SerializeToString())
        titles: list[str] = []
        errors: list[str] = []
        while True:
            message = ForwardMsg()
            message.ParseFromString(await asyncio.wait_for(ws.recv(), timeout=60))
            kind = message.WhichOneof("type")
            if kind == "delta" and message.delta.WhichOneof("type") == "new_element":
                element = message.delta.new_element
                if element.WhichOneof("type") == "heading":
                    titles.append(element.heading.body)
                if element.WhichOneof("type") == "exception":
                    tail = " ".join(element.exception.stack_trace[-2:])
                    errors.append(f"{element.exception.type}: {tail}")
            if kind == "script_finished":
                return titles, errors


@pytest.fixture
def runs(crew2_golden: Path, tmp_path: Path) -> Path:
    folder = tmp_path / "runs"
    shutil.copytree(crew2_golden, folder / crew2_golden.name)
    return folder


@pytest.mark.parametrize("path", list(PAGES))
def test_a_page_opened_directly_on_a_fresh_server_renders(runs, path):
    with server(runs) as port:
        titles, errors = asyncio.run(visit(port, path))
    assert errors == [], f"/{path} failed: {errors[0][:300]}"
    assert titles[:1] == [PAGES[path]], f"/{path} showed {titles[:1]}"


def test_reloading_and_moving_between_pages_on_one_server(runs):
    with server(runs) as port:
        for path in ["model_evaluation", "insights", "", "eda", "model_evaluation"]:
            titles, errors = asyncio.run(visit(port, path))
            assert errors == [] and titles[:1] == [PAGES[path]], (path, errors[:1])
