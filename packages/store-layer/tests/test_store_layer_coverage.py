"""T032 (US4): рантайм-проверка централизации Shared Store Layer (SC-007).

Проверяет: (1) штатные операции через API слоя пишутся в LEDGER и НЕ дают ложных
BYPASS; (2) прямой обход слоя (инстанциация store-класса + write-метод вне слоя)
детектируется guard'ом; (3) core-цикл (fetch store-фаза + report-цикл + cli score)
покрывает чтение И запись всех четырёх store'ов через слой, без BYPASS.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

from store_layer import api as layer
from store_layer import instrument

_REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(_REPO / "packages" / "filtering" / "tests"))
from fixtures import MATCH_MD, UPWORK_MD, WWR_MD  # noqa: E402

JOB = {
    "url": "https://x/c1", "title": "t1",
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


def test_layer_ops_recorded_without_false_positives(cfg):
    instrument.reset()
    with instrument.guard_direct_access():
        layer.write_scores_add("https://x/1", 90.0, None, "ok")
        layer.read_scores().by_url()
        layer.write_pending_add(dict(JOB, url="https://x/2"), "upwork", "match", ["r"])
        layer.read_pending().entries()
        layer.write_seen_mark(["https://x/2"])
        layer.read_seen().filter_new([{"url": "https://x/2"}])
        layer.write_resolved_add("https://x/2", "pass", "run", source="upwork")
        layer.read_resolved().contains("https://x/2")
    ledger, bypass = instrument.snapshot()
    assert bypass == [], f"ложные срабатывания guard'а: {bypass}"
    for store in instrument.STORES:
        assert ledger.get((store, "read"), 0) > 0, store
        assert ledger.get((store, "write"), 0) > 0, store


def test_direct_store_access_detected_as_bypass(cfg):
    from filtering.pending import PendingStore

    instrument.reset()
    with instrument.guard_direct_access():
        store = PendingStore()          # обход загрузки слоя
        store.add(dict(JOB), "upwork", "match", ["r"])  # обход записи слоя
    _ledger, bypass = instrument.snapshot()
    ops = {(s, o) for s, o, _ in bypass}
    assert ("pending", "__init__") in ops
    assert ("pending", "add") in ops
    # все bypass-вызовы происходят из кода ВНЕ пакета store-layer
    layer_dir = str(Path(instrument.__file__).resolve().parent)
    assert all(not caller.startswith(layer_dir) for _, _, caller in bypass)


def test_core_cycle_covers_all_stores_via_layer(cfg, monkeypatch):
    import asyncio

    from careerpilot_core import fetch as core_fetch
    from careerpilot_core import report as core_report
    from filtering.cli import cmd_score

    async def fake_sources(query, limit, browser=False, retry_delay=0.0):
        return {"upwork": [dict(JOB)]}, {}

    monkeypatch.setattr(core_fetch, "fetch_sources", fake_sources)

    instrument.reset()
    with instrument.guard_direct_access():
        # fetch-цикл: чтение seen + запись pending/seen через слой + артефакты
        result = asyncio.run(
            core_fetch.run_fetch_cycle("q", 5, browser_ok=False, retry_delay=0.0))
        # агентский скор: запись scores через слой (путь cli)
        cmd_score(JOB["url"], 90.0, None, "ok")
        # report-цикл: чтение всех store'ов + запись resolved
        core_report.run_report_cycle(
            Path(result["run_dir"]), write_report=lambda items, started: None)
    ledger, bypass = instrument.snapshot()
    assert bypass == [], f"обход слоя в core-цикле: {bypass}"
    for store in instrument.STORES:
        assert ledger.get((store, "read"), 0) > 0, f"{store}: нет чтений через слой"
        assert ledger.get((store, "write"), 0) > 0, f"{store}: нет записей через слой"