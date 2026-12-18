"""T024 (RED): паритет инструментов единого MCP с contracts/mcp-tools.md:
набор == 15 Upwork + 4 LinkedIn; `linkedin_upwork_search` и поле `filtered` ОТСУТСТВУЮТ;
ошибка источника → success=false/error без необработанного исключения;
инструменты не пишут в общие хранилища (SC-006/SC-007)."""
import asyncio

import pytest

UPWORK_TOOLS = {
    "upwork_search_jobs", "upwork_filter_jobs", "upwork_get_job_details",
    "upwork_list_job_links", "remote_ok_fetch", "weworkremotely_fetch",
    "all_remote_boards_fetch", "upwork_get_my_profile", "upwork_get_connects_balance",
    "upwork_get_profile_stats", "upwork_get_proposals", "upwork_get_proposal_details",
    "upwork_submit_proposal", "upwork_withdraw_proposal", "upwork_get_messages",
}
LINKEDIN_TOOLS = {
    "linkedin_search_jobs", "linkedin_search_jobs_direct",
    "linkedin_get_job_details", "linkedin_filter_job",
}


def _tool_names():
    from careerpilot_mcp import server as srv

    tools = asyncio.run(srv.mcp.list_tools())
    return {t.name for t in tools}


def test_tool_set_matches_contract():
    names = _tool_names()
    assert names == UPWORK_TOOLS | LINKEDIN_TOOLS
    assert "linkedin_upwork_search" not in names  # решение аудита паритета 2026-12-16


def test_linkedin_search_response_has_no_filtered_field(tmp_path, monkeypatch):
    from adapter_linkedin import platform as plat
    from careerpilot_mcp import server as srv

    monkeypatch.setenv("CAREERPILOT_CONFIG_DIR", str(tmp_path))

    async def fake_paginated(params):
        return [{"url": "https://x/1", "title": "t"}]

    monkeypatch.setattr(plat, "search_jobs_paginated", fake_paginated)
    res = asyncio.run(srv.linkedin_search_jobs(keywords="dev"))
    assert res["success"] is True
    assert "filtered" not in res  # поле исключено решением аудита
    assert res["data"] == [{"url": "https://x/1", "title": "t"}]


def test_source_error_returns_success_false_without_exception(tmp_path, monkeypatch):
    from adapter_linkedin import platform as plat
    from careerpilot_mcp import server as srv

    monkeypatch.setenv("CAREERPILOT_CONFIG_DIR", str(tmp_path))

    async def boom(params):
        raise RuntimeError("source down")

    monkeypatch.setattr(plat, "search_jobs_paginated", boom)
    res = asyncio.run(srv.linkedin_search_jobs(keywords="dev"))
    assert res["success"] is False
    assert res["data"] == []
    assert "source down" in res["error"]


def test_tools_do_not_write_shared_stores(tmp_path, monkeypatch):
    from adapter_upwork import platform as up

    monkeypatch.setenv("CAREERPILOT_CONFIG_DIR", str(tmp_path))

    from dedup import DedupStore
    from filtering import PendingStore

    def forbid(*a, **k):
        raise AssertionError("shared store write from tool")

    monkeypatch.setattr(DedupStore, "mark_seen", forbid)
    monkeypatch.setattr(DedupStore, "save", forbid)
    monkeypatch.setattr(PendingStore, "add", forbid)

    async def fake_search(params):
        return [{"url": "https://x/1"}]

    monkeypatch.setattr(up, "search_jobs", fake_search)
    # dedup=True: read-only фильтр по seen, без mark_seen/save
    assert asyncio.run(up.search_jobs_adapter("dev", dedup=True)) == [{"url": "https://x/1"}]

    # filter: pending-статус НЕ добавляется в очередь (добавляет core при fetch)
    class FakeDecision:
        status = type("S", (), {"value": "pending"})()
        stage = "match"
        reasons = ["r"]

        def to_dict(self):
            return {"status": "pending", "stage": "match", "reasons": ["r"]}

    monkeypatch.setattr(up, "filter_job", lambda job, source: FakeDecision())
    dec = up.filter_job_decision({"url": "https://x/2"})  # синхронная функция адаптера
    assert dec["status"] == "pending"  # без записи в pending