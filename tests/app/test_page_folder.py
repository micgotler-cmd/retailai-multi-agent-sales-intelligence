"""The page files must not live in a folder called `pages` next to the entry script: Streamlit
would run a page file directly on a deep link, skipping `streamlit_app.py` (see
tests/e2e/test_app_deep_links.py)."""

from __future__ import annotations

import re
from pathlib import Path

APP = Path(__file__).resolve().parents[2] / "app"


def test_there_is_no_pages_folder_next_to_the_entry_script():
    assert not (APP / "pages").exists(), (
        "a folder called pages brings back Streamlit's legacy routing"
    )


def test_every_registered_page_file_exists_in_the_views_folder():
    entry = (APP / "streamlit_app.py").read_text(encoding="utf-8")
    registered = re.findall(r'st\.Page\(\s*"([^"]+\.py)"', entry)
    assert len(registered) == 7  # six pages plus Pipeline & architecture (redesign E-1)
    for path in registered:
        assert path.startswith("views/") and (APP / path).is_file(), path
