import re
from dataclasses import replace
from html.parser import HTMLParser

import pytest

from app.application.services.report_renderer import render_html, render_markdown
from app.application.use_cases.get_experiment_results import ExperimentResults, PointResult
from app.domain.benchmarks.statistics import PERCENTILE_METHOD
from tests.application.experiment_fixtures import make_point, make_run, make_sweep, obs

MARKER = "SECRET-PROMPT-MARKER"
FIXED = "Comparisons in this report are not statistical significance tests."
HEADINGS = [
    "Methodology", "Question", "Environment", "Generation configuration", "Results",
    "Resources", "Warnings and failures", "Limitations",
]  # fmt: skip


def results(points=None, warnings=(), name="sweep-1", question="Does TTFT grow with context?",
            run=None, **exp_over):  # fmt: skip
    experiment = make_sweep("s1", name=name, question=question, sweep_targets=(16, 64), **exp_over)
    if points is None:
        points = (
            make_point("r1", index=0, label="context=16 tokens", prompt_tokens=16, kv=1600,
                       observations=obs(5)),
            make_point("r1", index=1, label="context=64 tokens", prompt_tokens=64, kv=6400,
                       observations=obs(25)),
        )  # fmt: skip
    pts = tuple(
        PointResult(i, r.point_label, (16, 64)[i], r, 0, r.kv_cache_estimate_bytes)
        for i, r in enumerate(points)
    )
    run = run or make_run("r1", "s1", status="completed", points_planned=2, points_done=2)
    return ExperimentResults(experiment, run, pts, tuple(warnings), PERCENTILE_METHOD)


def without_fixed(text):
    return text.replace(FIXED, "")


def test_markdown_has_the_documented_sections_in_order():
    md = render_markdown(results())
    positions = [md.index(f"## {h}") for h in HEADINGS]
    assert positions == sorted(positions)
    assert md.startswith("# INFERX experiment report: sweep-1")


def test_markdown_reports_methodology_and_percentile_rules():
    md = render_markdown(results())
    assert "inferx-bench-2" in md and PERCENTILE_METHOD in md
    assert "p50 needs at least 5" in md and "p95 at least 20" in md and "p99 at least 100" in md
    assert "insufficient samples (needs 20)" in md  # the 5-run point has no p95
    assert FIXED in md


def test_a_25_run_point_shows_a_real_p95_and_a_five_run_point_does_not():
    md = render_markdown(results())
    assert md.count("insufficient samples (needs 20)") >= 1
    rows = [line for line in md.splitlines() if line.startswith("| context=64 tokens")]
    assert rows and "insufficient samples (needs 20)" not in rows[0]


def test_kv_bytes_are_labelled_derived_and_resources_are_shown():
    md = render_markdown(results())
    assert "derived" in md.lower() and "1600" in md
    assert "% of one core" in md and "MB" in md and "gpu: not captured" in md.lower()


def test_resources_not_captured_is_stated_not_none():
    pts = (make_point("r1", index=0, label="context=16 tokens", resources=None),)
    md = render_markdown(results(pts))
    assert "not captured" in md and "None" not in md and "NaN" not in md


def test_no_comparative_or_significance_language_outside_the_fixed_sentence():
    for text in (render_markdown(results()), render_html(results())):
        lowered = without_fixed(text).lower()
        for word in ("faster", "slower", "significant"):
            assert word not in lowered


def test_failed_run_with_no_points_renders():
    res = results(
        points=(),
        warnings=("run ended failed after 0 of 3 planned points",),
        run=make_run("r1", "s1", status="failed", error_code="model_not_loaded"),
    )
    for text in (render_markdown(res), render_html(res)):
        assert "run ended failed after 0 of 3 planned points" in text
        assert "None" not in text and "NaN" not in text
        assert "No points were recorded" in text


def test_null_percentiles_and_missing_values_never_print_none_or_nan():
    pts = (make_point("r1", index=0, label="context=16 tokens", observations=obs(1)),)
    for text in (render_markdown(results(pts)), render_html(results(pts))):
        assert "None" not in text and "NaN" not in text and "nan" not in text.lower().split()


HOSTILE = "<script>alert(1)</script> | `tick` \n# not a heading\n- not a list [x](http://evil)"


def test_hostile_question_and_name_cannot_inject_html():
    html = render_html(results(question=HOSTILE, name="<script>alert(2)</script>"))
    assert "<script" not in html.lower()
    assert "&lt;script&gt;" in html

    class Collect(HTMLParser):
        def __init__(self):
            super().__init__()
            self.tags, self.attrs = set(), []

        def handle_starttag(self, tag, attrs):
            self.tags.add(tag)
            self.attrs.extend(attrs)

    parser = Collect()
    parser.feed(html)
    allowed = {
        "html", "head", "meta", "title", "style", "body", "h1", "h2", "h3", "p", "ul", "li",
        "table", "thead", "tbody", "tr", "th", "td", "code", "section", "div",
    }  # fmt: skip
    assert parser.tags <= allowed
    assert all(name in ("charset", "lang", "class") for name, _ in parser.attrs)


def test_html_is_self_contained():
    html = render_html(results(question=HOSTILE))
    assert html.lstrip().lower().startswith("<!doctype html>")
    assert '<meta charset="utf-8">' in html and "<style>" in html
    assert "src=" not in html and "<a " not in html and "href=" not in html and "<link" not in html
    assert "<script" not in html.lower() and "javascript:" not in html.lower()


def test_hostile_question_cannot_break_markdown_structure():
    md = render_markdown(results(question=HOSTILE))
    assert not any(line.startswith("# not a heading") for line in md.splitlines())
    assert not any(line.lstrip(">").lstrip().startswith("- not a list") for line in md.splitlines())
    assert sum(1 for line in md.splitlines() if line.startswith("# ")) == 1
    assert "<script>" not in md
    # all table rows within one table have the same column count
    tables, current = [], []
    for line in md.splitlines():
        if line.startswith("|"):
            current.append(len(re.findall(r"(?<!\\)\|", line)))
        elif current:
            tables.append(current)
            current = []
    if current:
        tables.append(current)
    assert tables and all(len(set(t)) == 1 for t in tables)


def test_a_normal_html_report_has_no_urls_at_all():
    assert "http" not in render_html(results()).lower()


def test_prompt_text_is_never_in_a_report():
    res = results()
    assert MARKER not in render_markdown(res) and MARKER not in render_html(res)


def test_html_and_markdown_agree_on_the_key_numbers():
    res = results()
    md, html = render_markdown(res), render_html(res)
    for token in ("context=16 tokens", "context=64 tokens", "1600", "6400", PERCENTILE_METHOD):
        assert token in md and token in html


def test_cancelled_and_failed_points_are_listed_in_the_warnings_section():
    pts = (replace(make_point("r1", index=0, label="context=16 tokens"), status="failed"),)
    res = results(
        pts, warnings=("point context=16 tokens failed part-way; its observations are incomplete",)
    )
    md = render_markdown(res)
    assert md.index("## Warnings and failures") < md.index(
        "point context=16 tokens failed part-way"
    )
    assert "point context=16 tokens failed part-way" in render_html(res)


@pytest.mark.parametrize("renderer", [render_markdown, render_html])
def test_repeat_experiment_renders_without_kv_or_targets(renderer):
    from tests.application.experiment_fixtures import make_repeat

    e = make_repeat("e1")
    r = make_point("rr", "e1", 0, "repeat", prompt_tokens=5, kv=None)
    res = ExperimentResults(
        e, make_run("rr", "e1", status="completed", points_planned=1, points_done=1),
        (PointResult(0, "repeat", None, r, 0, None),), (), PERCENTILE_METHOD,
    )  # fmt: skip
    text = renderer(res)
    assert "repeat" in text and "None" not in text


def test_numbers_are_not_escaped_but_a_leading_list_marker_in_user_text_is():
    md = render_markdown(results(question="1. first\n- second"))
    assert "\\10.0" not in md and "| 10.0 |" in md
    assert "> 1\\. first" in md or "> \\1. first" in md
    assert "> \\- second" in md
