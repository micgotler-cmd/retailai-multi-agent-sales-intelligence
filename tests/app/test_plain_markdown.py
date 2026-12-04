"""LLM-written Markdown on screens: no external images, links or URLs (security review)."""

from __future__ import annotations

import re

import pytest
from markdown_it import MarkdownIt

from app import common, product_names
from src.repositories import run_artifacts as ra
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
    at = start("views/insights.py")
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


# --- citations and the text around them stay (the three cases seen on the real run) ---------------


def links_in(text: str) -> list[str]:
    """Targets of the links and images a Markdown renderer would make of a text."""
    return [
        child.attrGet("href") or child.attrGet("src") or ""
        for token in MarkdownIt("commonmark").parse(text)
        for child in (token.children or [])
        if child.type in ("link_open", "image")
    ]


@pytest.mark.parametrize(
    "line",
    [
        "- For FOODS items the SNAP-day difference is 29.0% [F53] (2.63 [F51] vs 2.04 [F52]).",
        "- The largest weekly price range was 40.3% [F77] (FOODS_1_015). No promotion field.",
        "- Ridge improved by 0.30 units/item-day or 18.4% in test MAE for Ridge [F14][F15].",
        "- Three in a row [F1][F2][F3] and grouped [F4, F5] (days: 35 [F6]).",
        "- A range (1.38 to 66.7) after [F7]\n(on the next line) and [F8] [F9].",
    ],
)
def test_citations_numbers_and_ids_are_kept_exactly(line):
    assert plain(line) == line
    assert links_in(plain(line)) == []


def test_a_citation_at_the_start_of_a_line_with_a_colon_is_kept():
    shown = plain("[F12]: 3.4 units")
    assert "[F12]" in shown and "3.4 units" in shown and links_in(shown) == []


def test_names_are_added_to_the_kept_ids():
    line = "range was 40.3% [F77] (FOODS_1_015)."
    assert (
        product_names.annotate(plain(line)) == "range was 40.3% [F77] (Corn Flakes (FOODS_1_015))."
    )


HOSTILE = [
    "see [x]\n\n> [x]: //evil.example/a",
    "see [x]\n\n- [x]: //evil.example/a",
    "see [x]\n\n1. [x]: //evil.example/a",
    "see [x]\n\n[x]:\n//evil.example/a",
    "see [x]\n\n[x]: //evil.example/a",
    "see [x]\n\n> > - [x]:\n> > //evil.example/a",
    "cite [F1]\n\n> [F1]: //evil.example/a",
    "cite [F1][F2]\n\n[F2]: //evil.example/a",
    "cite [F1][F2]\n\n- [F1]: javascript:alert(1)",
    "[F1](//evil.example/a)",
    "[F1](javascript:alert(1))",
    '[F1](https://evil.example/a "t")',
    "[F1][x]\n\n> [x]: //evil.example/a",
    "[click][F1]\n\n[F1]: //evil.example/a",
    "[F14][F15](//evil.example/a)",
    "![F1](//evil.example/p.png)",
    "![F1][F2]\n\n> [F2]: //evil.example/p.png",
    "[![F1](//evil.example/i.png)](//evil.example/l)",
    "[F1] (//evil.example/a)",
    "[a\nb]\n\n[a\nb]: //evil.example/a",
    "<//evil.example> [y](<//evil.example/a b>)",
    "[F1][x](//evil.example/a)",
    "[[x][y]](//evil.example/a)",
    "[a\nb](//evil.example/a)",
    "~~~\n```\n~~~\n[x](//evil.example/a)\n```",
    "```\n````\n[x](//evil.example/a)\n```",
    "```\ncode\n   ```\n[x](//evil.example/a)\n```",
    "``` a`b\n[x](//evil.example/a)\n```",
    "<!--\n```\n-->\n[x](//evil.example/a)\n```",
]


@pytest.mark.parametrize("text", HOSTILE)
def test_hostile_text_makes_no_link_or_image(text):
    shown = plain(text)
    assert links_in(shown) == [], shown
    assert "https://" not in shown
    assert plain(shown) == shown or links_in(plain(shown)) == []


def test_combined_hostile_pieces_make_no_link_or_image():
    pieces = [
        "[F1]",
        "[x]",
        "![y]",
        "(//evil.example)",
        "[F2]: ",
        "[x]: ",
        "> ",
        "- ",
        " ",
        "\n",
        "\n\n",
        "//evil.example/a",
        "(javascript:alert(1))",
        "]",
        "[",
        "```",
        "````",
        "~~~",
        "   ",
        "<!--",
        "-->",
        "<div>",
        "a`b",
    ]
    import random

    rng = random.Random(42)
    for _ in range(40_000):
        text = "".join(rng.choice(pieces) for _ in range(rng.randint(2, 12)))
        assert links_in(plain(text)) == [], repr(text)


def test_real_report_shapes_keep_every_citation_and_number(tool_run):
    original = (tool_run / "insights.md").read_text(encoding="utf-8")
    body = original.replace(ra.FALLBACK_MARKER, "")
    tokens = re.compile(r"\[F\d+\]|\d+\.\d+|\b[A-Z]+_\d_\d{3}\b")
    assert tokens.findall(plain(body)) == tokens.findall(body) and tokens.findall(body)


@pytest.mark.parametrize("page", ["views/insights.py", "views/model_evaluation.py"])
def test_the_screens_show_the_kept_text(crew2_run, page):
    line = "Difference 29.0% [F53] (2.63 [F51] vs 2.04 [F52]); test MAE [F14][F15]."
    (crew2_run / "insights.md").write_text(f"# I\n\n{line}\n", encoding="utf-8")
    for name in ("evaluation_report.md", "model_card.md"):
        (crew2_run / name).write_text(f"# R\n\n## Limitations\n\n{line}\n", encoding="utf-8")
    shown = [m.value for m in start(page).markdown if line in m.value]
    assert len(shown) == (1 if page == "views/insights.py" else 3)  # limitations, report, card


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
