"""T026 (RED): нейтральная оркестрация Core: report-цикл и fetch-цикл;
ошибка отдельного адаптера не убивает цикл; отсутствие необязательных данных
не роняет обработку; структура результата; journal-first (нет неразрешённых side effects)."""
import json
import sys
from datetime import datetime
from pathlib import Path

import pytest

from store_layer import api as layer

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "packages" / "filtering" / "tests"))
from fixtures import MATCH_MD, UPWORK_MD, WWR_MD  # noqa: E402

UPWORK_JOB = {
    "url": "https://x/r1", "title": "t1",
    "client": {"payment_verified": True, "hire_history": True, "location": "US"},
    "budget_type": "fixed", "proposals": 5, "posted": "just posted",
}


@pytest.fixture()
def cfg(tmp_path, monkeypatch):
    d = tmp_path / "cfg"
    (d / "Filters").mkdir(parents=True)
    (d / "Filters" / "UPWORK.md").write_text(UPWORK_MD, encoding="utf-8")
    (d / "Filters" / "WE_WORK_REMOTELY.md").write_text(WWR_MD, encoding="utf-8")
    (d / "MATCH_FILTER.md").write_text(MATCH_MD, encoding="utf-8")
    (d / "runs").mkdir(parents=True)
    monkeypatch.setenv("CAREERPILOT_CONFIG_DIR", str(d))
    return d


def _seed_run(cfg, name="2026-12-16_10-00", candidates=None):
    rd = cfg / "runs" / name
    rd.mkdir(parents=True, exist_ok=True)
    if candidates is None:
        candidates = [{
            "job": dict(UPWORK_JOB),
            "source": "upwork",
        }]
    (rd / "candidates.json").write_text(json.dumps(candidates))
    (rd / "summary.json").write_text(json.dumps({
        "started_at": datetime(2026, 12, 16, 10, 0).isoformat(),
        "query": "q",
        "summary": {"upwork": {"fetched": 1, "new": 1, "pass": 0, "skip": 0,
                               "pending": 0, "candidate": 1}},
    }))
    return rd


def test_report_orchestration_success_resolves_scored(cfg):
    from careerpilot_core import report

    rd = _seed_run(cfg)
    layer.write_scores_add("https://x/r1", 90.0, None, "ok")
    rc = report.run_report_cycle(rd, write_report=lambda items, started: None)
    assert rc == 0
    assert layer.read_resolved().contains("https://x/r1")
    assert layer.read_pending().entries() == []  # resolved покидает очередь


def test_report_journal_first_on_resolved_write_failure(cfg, monkeypatch):
    """Краш/journal-write failure: кандидат НЕ теряется — re-queue в pending."""
    from careerpilot_core import report

    rd = _seed_run(cfg)
    layer.write_scores_add("https://x/r1", 90.0, None, "ok")

    def boom(*a, **k):
        raise OSError("journal write failed")

    monkeypatch.setattr(layer, "write_resolved_add", boom)
    report.run_report_cycle(rd, write_report=lambda items, started: None)
    urls = [e["url"] for e in layer.read_pending().entries()]
    assert "https://x/r1" in urls  # кандидат в очереди — не потерян
    assert not layer.read_resolved().contains("https://x/r1")


def test_report_missing_optional_data_keeps_pending(cfg):
    """Кандидат без скора (необязательные данные отсутствуют) остаётся pending."""
    from careerpilot_core import report

    _seed_run(cfg)
    report.run_report_cycle(
        cfg / "runs" / "2026-12-16_10-00",
        write_report=lambda items, started: None,
    )
    urls = [e["url"] for e in layer.read_pending().entries()]
    assert "https://x/r1" in urls  # unscored -> pending, без краша
    assert not layer.read_resolved().contains("https://x/r1")


def test_fetch_sources_adapter_error_isolated(cfg, monkeypatch):
    """Ошибка одного адаптера не убивает fetch: остальные источники работают."""
    from adapter_linkedin import platform as li
    from adapter_upwork import platform as up
    from careerpilot_core import fetch as core_fetch

    async def boom(*a, **k):
        raise RuntimeError("upwork down")

    async def ok_li(req):
        return {"success": True, "data": [{"url": "https://x/li", "title": "li"}]}

    async def ok_ro(limit=50, tags=None):
        return [{"url": "https://x/ro", "title": "ro"}]

    async def ok_wwr(limit=50, category=None):
        return []

    monkeypatch.setattr(up, "search_jobs_adapter", boom)
    monkeypatch.setattr(li, "search_jobs_direct_adapter", ok_li)
    monkeypatch.setattr(up, "remote_ok_fetch_adapter", ok_ro)
    monkeypatch.setattr(up, "weworkremotely_fetch_adapter", ok_wwr)

    import asyncio
    sources, errors = asyncio.run(
        core_fetch.fetch_sources("q", limit=5, retry_delay=0.0)
    )
    assert "upwork" in errors  # ошибка зафиксирована
    assert set(sources) == {"linkedin", "remoteok", "weworkremotely"}
    assert sources["remoteok"][0]["url"] == "https://x/ro"


def test_run_fetch_cycle_result_structure_and_artifacts(cfg, monkeypatch):
    """Структура результата fetch-цикла + атомарные артефакты + stamp."""
    from adapter_linkedin import platform as li
    from adapter_upwork import platform as up
    from careerpilot_core import fetch as core_fetch

    async def ok_up(query, **k):
        return [dict(UPWORK_JOB, url="https://x/up", title="up")]

    async def ok_li(req):
        return {"success": True, "data": []}

    async def ok_ro(limit=50, tags=None):
        return []

    async def ok_wwr(limit=50, category=None):
        return []

    monkeypatch.setattr(up, "search_jobs_adapter", ok_up)
    monkeypatch.setattr(li, "search_jobs_direct_adapter", ok_li)
    monkeypatch.setattr(up, "remote_ok_fetch_adapter", ok_ro)
    monkeypatch.setattr(up, "weworkremotely_fetch_adapter", ok_wwr)

    import asyncio
    result = asyncio.run(core_fetch.run_fetch_cycle("q", limit=5, browser_ok=True,
                                                    retry_delay=0.0))
    assert set(result["summary"]) == {"upwork", "linkedin", "remoteok", "weworkremotely"}
    assert result["summary"]["upwork"]["candidate"] == 1
    rd = Path(result["run_dir"])
    assert (rd / "candidates.json").exists()
    assert (rd / "summary.json").exists()
    assert (rd / ".fetch_complete").exists()  # stamp после артефактов
    # кандидат в pending через store-layer
    assert [e["url"] for e in layer.read_pending().entries()] == ["https://x/up"]