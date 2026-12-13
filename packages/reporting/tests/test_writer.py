"""Reporting writer tests: structure, sorting, naming, collisions, Pass-only rule."""

from datetime import datetime

import pytest

from reporting.cli import _load_items, main
from reporting.writer import SOURCES, ReportJob, render_report, write_run_report


def job(source="upwork", title="T", url="https://x", pct=80.0):
    return ReportJob(source=source, title=title, url=url, match_percent=pct)


def test_file_name_is_run_start_time(tmp_path):
    started = datetime(2026, 12, 10, 14, 30)
    path = write_run_report([job()], started, jobs_dir=tmp_path)
    assert path == tmp_path / "2026-12-10" / "14-30.md"
    assert path.exists()


def test_collision_gets_suffix(tmp_path):
    started = datetime(2026, 12, 10, 14, 30)
    p1 = write_run_report([job(title="A")], started, jobs_dir=tmp_path)
    p2 = write_run_report([job(title="B")], started, jobs_dir=tmp_path)
    assert p1.name == "14-30.md"
    assert p2.name == "14-30-2.md"
    p3 = write_run_report([job(title="C")], started, jobs_dir=tmp_path)
    assert p3.name == "14-30-3.md"


def test_frontmatter_and_related_depth(tmp_path):
    started = datetime(2026, 12, 10, 14, 30)
    content = render_report([job()], started)
    assert 'title: "Jobs run — 2026-12-10 14:30"' in content
    assert "date: 2026-12-10" in content
    assert "time: 14:30" in content
    assert "source: cron_run" in content
    # Jobs/<date>/<time>.md → two levels up to Agent/CareerPilot
    assert "[[../../Profile/profile|" in content
    assert "[[../../Config/settings|" in content


def test_sorted_by_match_descending(tmp_path):
    started = datetime(2026, 12, 10, 14, 30)
    jobs = [job(title="low", pct=73), job(title="high", pct=92), job(title="mid", pct=81)]
    content = render_report(jobs, started)
    upwork_section = content.split("## 🟣 Upwork")[1].split("## 🌐")[0]
    positions = [upwork_section.index(t) for t in ("high", "mid", "low")]
    assert positions == sorted(positions)  # 92 → 81 → 73 order in text


def test_all_sources_present_even_when_empty(tmp_path):
    started = datetime(2026, 12, 10, 14, 30)
    content = render_report([job(source="linkedin")], started)
    for key, heading in SOURCES:
        assert f"## {heading}" in content
    assert content.count("_Нет подходящих вакансий_") == 3  # all but linkedin


def test_empty_run_creates_file_with_zero(tmp_path):
    started = datetime(2026, 12, 10, 14, 30)
    path = write_run_report([], started, jobs_dir=tmp_path)
    content = path.read_text(encoding="utf-8")
    assert "**Vacancies passed:** 0" in content
    assert path.exists()


def test_match_group_heading_and_percent_format(tmp_path):
    started = datetime(2026, 12, 10, 14, 30)
    content = render_report([job(pct=92.4)], started)
    assert "### ✅ Match (70–100%)" in content
    assert "— Match 92%" in content


def test_unknown_source_raises():
    with pytest.raises(ValueError, match="unknown source"):
        render_report([job(source="rabota")], datetime(2026, 12, 10, 14, 30))


def test_from_decision_pass_only():
    decision = {
        "status": "pass",
        "source": "upwork",
        "url": "https://u/1",
        "match": {"match_percent": 88.0},
    }
    item = ReportJob.from_decision(decision, {"title": "Backend Dev"})
    assert item is not None
    assert (item.source, item.title, item.match_percent) == ("upwork", "Backend Dev", 88.0)

    for status in ("skip", "pending"):
        assert ReportJob.from_decision({**decision, "status": status}, {"title": "x"}) is None


def test_cli_load_items_drops_non_pass(tmp_path, monkeypatch):
    monkeypatch.setenv("CAREERPILOT_CONFIG_DIR", str(tmp_path / "Config"))
    (tmp_path / "Config").mkdir()
    items = _load_items([
        {"source": "upwork", "title": "A", "url": "https://u", "match_percent": 90},
    ])
    assert len(items) == 1
    dropped = _load_items([
        {"decision": {"status": "skip", "source": "upwork", "url": "https://s"},
         "job": {"title": "skipped"}},
    ])
    assert dropped == []  # skip/pending never enter the report


def test_cli_writes_via_env(tmp_path, monkeypatch, capsys):
    import reporting.config as cfg

    monkeypatch.setenv("CAREERPILOT_CONFIG_DIR", str(tmp_path / "Config"))
    (tmp_path / "Config").mkdir()
    payload = [{"source": "upwork", "title": "A", "url": "https://u", "match_percent": 90}]
    file = tmp_path / "in.json"
    file.write_text(__import__("json").dumps(payload), encoding="utf-8")
    rc = main(["write", "--file", str(file), "--started-at", "2026-12-10T14:30:00"])
    out = capsys.readouterr().out.strip()
    assert rc == 0
    assert out == str(tmp_path / "Jobs" / "2026-12-10" / "14-30.md")
    assert (tmp_path / "Jobs" / "2026-12-10" / "14-30.md").exists()