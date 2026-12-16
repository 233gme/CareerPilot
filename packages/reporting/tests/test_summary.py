"""build_run_summary: Telegram summary format (user decision 2026-12-15)."""

from datetime import datetime

from reporting import ReportJob, build_run_summary

STARTED = datetime(2026, 12, 13, 18, 30)


def _items(n: int) -> list[ReportJob]:
    return [
        ReportJob(source="upwork", title=f"Job {i}", url=f"https://x/{i}", match_percent=80.0 + i)
        for i in range(n)
    ]


def test_summary_header_and_sources():
    summary = {
        "upwork": {"fetched": 5, "new": 2, "pass": 1, "skip": 1, "pending": 0},
        "remoteok": {"fetched": 20, "new": 3, "pass": 0, "skip": 3, "pending": 0},
    }
    text = build_run_summary(summary, _items(1), "Jobs/2026-12-13.md", STARTED, query="backend")
    lines = text.splitlines()
    assert lines[0] == "CareerPilot - done"
    assert lines[1] == "2026-12-13 18:30 | query: backend"
    assert any(l.startswith("- upwork:") and "pass=1" in l for l in lines)
    assert any(l.startswith("- remoteok:") for l in lines)
    merged = "Pass: 1 | Report: ready"
    assert merged in lines
    assert lines[lines.index(merged) + 1] == "  - Job 0 — 80% (upwork)"


def test_summary_counts_pass_through():
    text = build_run_summary(
        {"weworkremotely": {"fetched": 4, "cf": 1}}, [], "p.md", STARTED
    )
    assert "- weworkremotely:" in text
    assert "cf=1" in text
    assert "Pass: 0 | Report: ready" in text


def test_summary_error_source_shown():
    text = build_run_summary(
        {"upwork": {"fetched": 0, "new": 0, "pass": 0, "skip": 0,
                    "pending": 0, "candidate": 0, "error": 1}},
        [], "p.md", STARTED,
    )
    assert "- upwork:" in text and "error=1" in text


def test_summary_truncates_long_pass_list():
    text = build_run_summary({}, _items(15), "p.md", STARTED, max_items=10)
    assert text.count("  - ") == 10
    assert "... +5 more" in text


def test_summary_without_query_has_no_query_suffix():
    text = build_run_summary({}, [], "p.md", STARTED)
    assert text.splitlines()[1] == "2026-12-13 18:30"


def test_summary_overflow_line_optional():
    text = build_run_summary(
        {"upwork": {"fetched": 1, "pass": 1}}, _items(1), "p.md", STARTED,
        query="q", overflow=3,
    )
    assert any("pending overflow: 3" in l for l in text.splitlines())
    quiet = build_run_summary({}, [], "p.md", STARTED)
    assert "overflow" not in quiet