"""T025 (RED): парсит-эквивалентность Upwork-адаптера: старые инструменты и новый
адаптер на одинаковых входных данных дают эквивалентный результат; side-effects в
хранилища отличаются только так, как предписано контрактом (записи удалены)."""
import asyncio
import json

import pytest

import importlib.util

# T046: паритет со СТАРЫМ сервером проверяется только пока legacy-пакет
# установлен в workspace; после исключения из workspace (T046) и удаления
# (T042) эти тесты корректно пропускаются (паритет подтверждён в T024/T025).
LEGACY_UPWORK = importlib.util.find_spec("upwork_mcp") is not None

JOB = {"url": "https://x/p1", "title": "t", "location": "Anywhere in the World"}


@pytest.fixture()
def cfg(tmp_path, monkeypatch):
    monkeypatch.setenv("CAREERPILOT_CONFIG_DIR", str(tmp_path))
    return tmp_path


@pytest.mark.skipif(not LEGACY_UPWORK, reason="legacy upwork-mcp not installed (post-T046/T042)")
def test_upwork_search_parity_data_equal_side_effect_differs(cfg, monkeypatch):
    from upwork_mcp import server as old_srv
    from upwork_mcp.tools import jobs as upjobs
    from adapter_upwork import platform as up

    async def fake_search(params):
        return [dict(JOB)]

    monkeypatch.setattr(upjobs, "search_jobs", fake_search)
    monkeypatch.setattr(old_srv, "search_jobs", fake_search)
    monkeypatch.setattr(up, "search_jobs", fake_search)

    # новый адаптер primero (config ещё пуст): данные эквивалентны старому
    new_res = asyncio.run(up.search_jobs_adapter("dev", dedup=True))
    old_res = asyncio.run(old_srv.upwork_search_jobs(query="dev", dedup=True))
    assert old_res == new_res == [JOB]  # данные эквивалентны
    # старый инструмент записал seen (исторический side-effect); новый — нет (FR-010)
    dead = json.loads((cfg / "dead_urls.json").read_text())
    assert JOB["url"] in dead["urls"]


@pytest.mark.skipif(not LEGACY_UPWORK, reason="legacy upwork-mcp not installed (post-T046/T042)")
def test_upwork_filter_parity_pending_write_removed(cfg, monkeypatch):
    from upwork_mcp import server as old_srv
    from filtering import engine as fengine
    from adapter_upwork import platform as up

    class FakeDecision:
        status = type("S", (), {"value": "pending"})()
        stage = "match"
        reasons = ["awaiting agent score"]

        def to_dict(self):
            return {"status": "pending", "stage": "match",
                    "reasons": ["awaiting agent score"]}

    monkeypatch.setattr(fengine, "filter_job", lambda job, source: FakeDecision())
    monkeypatch.setattr(old_srv, "filter_job", lambda job, source: FakeDecision())
    monkeypatch.setattr(up, "filter_job", lambda job, source: FakeDecision())

    old_res = asyncio.run(old_srv.upwork_filter_jobs(dict(JOB)))
    new_res = up.filter_job_decision(dict(JOB))  # синхронная функция адаптера
    assert old_res == new_res  # решение фильтрации эквивалентно
    # старый добавил pending; новый — нет
    pend = json.loads((cfg / "pending.json").read_text())
    assert len(pend["entries"]) == 1


def test_linkedin_tools_absent_in_upwork_adapter():
    from adapter_upwork import platform as up

    for name in ("linkedin", "search_jobs_paginated", "search_jobs_direct_adapter",
                 "filter_job_adapter"):
        assert not hasattr(up, name)