"""Date-file report writer tests: Jobs/<date>.md (user decision 2026-12-15)."""

import re
from datetime import datetime

import pytest

from reporting.cli import _load_items, main
from reporting.writer import SOURCES, ReportJob, write_run_report


def job(source="linkedin", title="A", url="u1", pct=80.0, found="10:30"):
    return ReportJob(source=source, title=title, url=url, match_percent=pct, found_at=found)


def test_creates_date_file_with_frontmatter_and_blocks(tmp_path):
    started = datetime(2026, 12, 15, 10, 30)
    path = write_run_report(
        [job(pct=74.0, url="u-li", found="23:05"),
         job(pct=81.0, url="u-up", source="upwork", found="10:30")],
        started, jobs_dir=tmp_path,
    )
    assert path == tmp_path / "2026-12-15.md"
    assert path is not None
    text = path.read_text(encoding="utf-8")
    assert text.startswith("---\ndate: 2026-12-15\ncreated time: 10:30\n")
    assert 'Vacancies: "2"' in text
    assert "updated time" not in text
    assert re.search(r'"\d{2}:\d{2}": 2', text)  # run history property
    assert "LinkedIn: 1" not in text  # no per-platform counts in frontmatter
    assert "Upwork: 1" not in text
    body = text.split("---", 2)[2]
    assert "RemoteOK" not in body  # platforms with nothing get no block
    assert "We Work Remotely" not in body
    assert "- 23:05 [A](u-li) — Match 74%" in text
    assert "- 10:30 [A](u-up) — Match 81%" in text
    assert "✅" not in text
    assert "---" in body  # separator between blocks


def test_zero_day_creates_file_without_blocks(tmp_path):
    started = datetime(2026, 12, 15, 10, 30)
    path = write_run_report([], started, jobs_dir=tmp_path)
    assert path == tmp_path / "2026-12-15.md"
    text = path.read_text(encoding="utf-8")
    assert 'Vacancies: "0"' in text
    assert re.search(r'"\d{2}:\d{2}": 0', text)  # zero-pass run history
    assert "## " not in text  # no platform blocks when nothing passed
    assert "LinkedIn" not in text


def test_append_updates_counts_and_keeps_created_time(tmp_path, monkeypatch):
    import reporting.writer as w

    class _FakeDT(datetime):
        _now = datetime(2026, 12, 15, 10, 35)

        @classmethod
        def now(cls, tz=None):
            return _FakeDT._now

    monkeypatch.setattr(w, "datetime", _FakeDT)
    write_run_report([job(pct=74.0, url="u-li")], datetime(2026, 12, 15, 10, 30),
                     jobs_dir=tmp_path)
    _FakeDT._now = datetime(2026, 12, 15, 14, 5)
    path = write_run_report(
        [job(pct=90.0, url="u-li2", found="14:05"),
         job(pct=70.0, url="u-up", source="upwork", found="14:05")],
        datetime(2026, 12, 15, 14, 5), jobs_dir=tmp_path,
    )
    assert path is not None
    text = path.read_text(encoding="utf-8")
    assert 'Vacancies: "3"' in text
    assert "LinkedIn: 2" not in text
    assert "Upwork: 1" not in text
    assert "created time: 10:30" in text  # first run time kept
    assert "updated time" not in text
    entries = re.findall(r'^"(\d{2}:\d{2})": (\d+)$', text, re.M)
    assert [n for _, n in entries] == ["1", "2"]  # delta per run
    li_block = text.split("## LinkedIn")[1].split("---")[0]
    assert li_block.index("Match 90%") < li_block.index("Match 74%")  # best first in run


def test_duplicate_url_skipped(tmp_path):
    write_run_report([job(url="u-li", pct=74.0)], datetime(2026, 12, 15, 10, 30),
                     jobs_dir=tmp_path)
    path = write_run_report(
        [job(url="u-li", pct=99.0, found="12:00")],
        datetime(2026, 12, 15, 12, 0), jobs_dir=tmp_path,
    )
    assert path is not None
    text = path.read_text(encoding="utf-8")
    assert text.count("u-li") == 1
    assert 'Vacancies: "1"' in text


def test_unknown_source_raises(tmp_path):
    with pytest.raises(ValueError, match="unknown source"):
        write_run_report([job(source="rabota")], datetime(2026, 12, 15, 10, 30),
                         jobs_dir=tmp_path)


def test_from_decision_pass_only_and_found_at():
    decision = {
        "status": "pass",
        "source": "upwork",
        "url": "https://u/1",
        "match": {"match_percent": 88.0},
    }
    item = ReportJob.from_decision(decision, {"title": "Backend Dev"}, found_at="09:00")
    assert item is not None
    assert (item.source, item.title, item.match_percent, item.found_at) == (
        "upwork", "Backend Dev", 88.0, "09:00")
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
    monkeypatch.setenv("CAREERPILOT_CONFIG_DIR", str(tmp_path / "Config"))
    (tmp_path / "Config").mkdir()
    payload = [{"source": "upwork", "title": "A", "url": "https://u",
                "match_percent": 90, "found_at": "14:30"}]
    file = tmp_path / "in.json"
    file.write_text(__import__("json").dumps(payload), encoding="utf-8")
    rc = main(["write", "--file", str(file), "--started-at", "2026-12-10T14:30:00"])
    out = capsys.readouterr().out.strip()
    assert rc == 0
    assert out == str(tmp_path / "Jobs" / "2026-12-10.md")
    assert (tmp_path / "Jobs" / "2026-12-10.md").exists()