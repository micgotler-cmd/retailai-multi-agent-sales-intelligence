"""LLM-written Markdown on screens: no external images, links or URLs (security review)."""

from __future__ import annotations

import pytest

from app import common
from tests.app.test_streamlit_app import start

plain = common.plain_markdown


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("![chart](https://evil.example/x.png?d=1)", "chart"),
        ("![](https://evil.example/pixel.gif)", "(image removed)"),
        ("![alt][ref]", "alt"),
        ("[click here](https://evil.example/a)", "click here"),
        ("[click here][ref]", "click here"),
        ("[click](javascript:alert(1))", "click"),
        ("[a](<https://evil.example>)", "a"),
        ("see https://evil.example/path?q=1 now", f"see {common.LINK_REMOVED} now"),
        ("see HTTP://EVIL.EXAMPLE now", f"see {common.LINK_REMOVED} now"),
        ("go to www.evil.example today", f"go to {common.LINK_REMOVED} today"),
        ("<https://evil.example/x>", common.LINK_REMOVED),
        (
            "<mailto:a@evil.example> and <a@evil.example>",
            f"{common.LINK_REMOVED} and {common.LINK_REMOVED}",
        ),
        ("ftp://evil.example/file", common.LINK_REMOVED),
    ],
)
def test_images_links_and_urls_are_removed(text, expected):
    assert plain(text) == expected


def test_link_definitions_are_removed():
    text = 'Text [x][ref]\n\n[ref]: https://evil.example/\n[other]: <https://evil.example> "t"\n'
    out = plain(text)
    assert "evil" not in out and "Text x" in out


def test_nested_and_split_constructs_leave_nothing_loadable():
    for text in (
        "[![img](https://evil.example/i.png)](https://evil.example/l)",
        "![a](https://evil.example/1.png) and ![b](https://evil.example/2.png)",
        "[a](https://evil.example/(x))",
        "![a](https://evil.example/(x)) tail",
    ):
        out = plain(text)
        assert "evil.example" not in out and "](" not in out and ")" not in out.replace("tail", "")


def test_normal_insight_text_is_unchanged():
    text = (
        "# Insights\n\n"
        "## Demand\n\n"
        "- Sunday averages 2.31 [F39] units per item per day, **the highest** weekday [F40].\n"
        "- FOODS has 74.2% [F11] of all units.\n\n"
        "| Day | Units |\n|---|---|\n| Sun | 2.31 |\n\n"
        "1. First point\n2. Second *point*\n\n> A quote\n"
    )
    assert plain(text) == text
    assert plain(plain(text)) == plain(text)  # idempotent


def test_code_fences_are_left_alone():
    text = "before https://evil.example\n\n```\nhttps://in.code/example\n```\n\nafter"
    out = plain(text)
    assert "https://in.code/example" in out and "evil.example" not in out


def test_the_insights_page_shows_agent_text_without_links_or_images(tool_run):
    (tool_run / "insights.md").write_text(
        "# Insights\n\nSunday is busy [F1].\n\n![x](https://evil.example/p.png?leak=1)\n\n"
        "[read more](https://evil.example/a) or see https://evil.example/b\n",
        encoding="utf-8",
    )
    at = start("pages/insights.py")
    shown = " ".join(m.value for m in at.markdown)
    assert "Sunday is busy [F1]" in shown and "read more" in shown
    assert "evil.example" not in shown and "](" not in shown
    assert all(not m.proto.allow_html for m in at.markdown)


@pytest.mark.parametrize(
    "text",
    ["[" * 50_000, "![" * 30_000, "[a](" + "(" * 50_000, "[a](" + "x" * 200_000, "[x" * 40_000],
)
def test_hostile_input_cannot_make_the_cleaner_slow(text):
    import time

    start_time = time.perf_counter()
    plain(text)
    assert time.perf_counter() - start_time < 1.0


# --- markdown_section: the Limitations panel takes one section of the model card --------------------

CARD = (
    "# Card\n\n## Model\n- a\n\n## Limitations\n- one\n- two [F1]\n\n```\n## inside a fence\n```\n\n"
    "- three\n\n## Ethical considerations\n- other\n"
)


def test_a_section_is_returned_up_to_the_next_heading():
    section = common.markdown_section(CARD, "Limitations")
    assert section.startswith("- one") and section.endswith("- three")
    assert "Ethical" not in section and "- a" not in section and "inside a fence" in section


@pytest.mark.parametrize("title", ["limitations", " Limitations ", "LIMITATIONS"])
def test_the_title_match_ignores_case_and_spaces(title):
    assert common.markdown_section(CARD, title) is not None


@pytest.mark.parametrize(
    "text",
    [
        "",
        "no headings here",
        "## Limitations\n",
        "## Limitations\n\n\n## Next\nx",
        "# Limitations\n- x",
    ],
)
def test_a_missing_or_empty_section_is_none(text):
    assert common.markdown_section(text, "Limitations") is None


def test_a_heading_inside_a_code_fence_does_not_end_the_section():
    text = "## Limitations\n- a\n```\n## Next\n```\n- b\n"
    assert common.markdown_section(text, "Limitations") == "- a\n```\n## Next\n```\n- b"


def test_a_section_still_has_to_go_through_plain_markdown():
    text = "## Limitations\n- see [here](https://evil.example)\n"
    assert "evil.example" in common.markdown_section(text, "Limitations")  # not cleaned by itself
    assert "evil.example" not in common.plain_markdown(common.markdown_section(text, "Limitations"))
