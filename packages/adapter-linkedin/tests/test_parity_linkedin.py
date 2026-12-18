"""T025 (RED): парсит-эквивалентность LinkedIn-адаптера: новые 4 инструмента
эквивалентны старым HTTP-endpoints на одинаковых входных данных; side-effects
(дедуп-запись, поле `filtered`) отличаются только так, как предписано контрактом."""
import asyncio
import importlib.util
import json
import sys
from pathlib import Path

import pytest

# T046: паритет со СТАРЫМ сервером только пока legacy-пакет установлен;
# после исключения из workspace (T046) / удаления (T042) тесты пропускаются.
LEGACY_LINKEDIN = importlib.util.find_spec("linkedin_mcp") is not None

JOB = {"url": "https://x/l1", "title": "t", "location": "Anywhere in the World"}

_REPO = Path(__file__).resolve().parents[3]
_OLD_SERVER_PATH = _REPO / "packages" / "linkedin-mcp" / "src" / "server.py"


def _load_old_server():
    """Старый LinkedIn-сервер лежит вне пакета (src/server.py) — грузим по пути."""
    spec = importlib.util.spec_from_file_location("linkedin_old_server", _OLD_SERVER_PATH)
    mod = importlib.util.module_from_spec(spec)
    sys.modules.setdefault("linkedin_old_server", mod)
    spec.loader.exec_module(mod)
    return mod


class Req:
    def __init__(self, **kw):
        self.__dict__.update(kw)


@pytest.fixture()
def cfg(tmp_path, monkeypatch):
    monkeypatch.setenv("CAREERPILOT_CONFIG_DIR", str(tmp_path))
    return tmp_path


@pytest.mark.skipif(not LEGACY_LINKEDIN, reason="legacy linkedin-mcp not installed (post-T046/T042)")
def test_linkedin_search_parity_data_equal_filtered_removed(cfg, monkeypatch):
    old_srv = _load_old_server()
    from linkedin_mcp.tools import jobs as lijobs
    from adapter_linkedin import platform as li

    async def fake_paginated(params):
        return [dict(JOB)]

    monkeypatch.setattr(lijobs, "search_jobs_paginated", fake_paginated)
    monkeypatch.setattr(old_srv, "search_jobs_paginated", fake_paginated)
    monkeypatch.setattr(li, "search_jobs_paginated", fake_paginated)

    req = Req(keywords="dev", location="", distance=25, time_posted="any", job_type="",
              experience_level="", work_type="", easy_apply=False, limit=20, dedup=True)
    new_res = asyncio.run(li.search_jobs_adapter(
        {"keywords": "dev", "dedup": True}))  # до записи seen старым инструментом
    old_res = asyncio.run(old_srv.api_search_jobs(req)).model_dump()
    assert old_res["data"] == new_res["data"] == [JOB]  # данные эквивалентны
    assert "filtered" in old_res  # старое поле существует...
    assert "filtered" not in new_res  # ...и исключено в новом контракте
    # старый записал seen; новый — нет (FR-010)
    dead = json.loads((cfg / "dead_urls.json").read_text())
    assert JOB["url"] in dead["urls"]


@pytest.mark.skipif(not LEGACY_LINKEDIN, reason="legacy linkedin-mcp not installed (post-T046/T042)")
def test_linkedin_details_parity(cfg, monkeypatch):
    old_srv = _load_old_server()
    from linkedin_mcp.tools import jobs as lijobs
    from adapter_linkedin import platform as li

    async def fake_details(params):
        return {"title": "d", "url": JOB["url"]}

    monkeypatch.setattr(lijobs, "get_job_details", fake_details)
    monkeypatch.setattr(old_srv, "get_job_details", fake_details)
    monkeypatch.setattr(li, "get_job_details", fake_details)

    old_res = asyncio.run(old_srv.api_get_job_details(Req(job_url=JOB["url"])))
    new_res = asyncio.run(li.get_job_details_adapter(Req(job_url=JOB["url"])))
    assert old_res == new_res == {"success": True,
                                  "data": {"title": "d", "url": JOB["url"]}}


@pytest.mark.skipif(not LEGACY_LINKEDIN, reason="legacy linkedin-mcp not installed (post-T046/T042)")
def test_linkedin_filter_parity(cfg, monkeypatch):
    old_srv = _load_old_server()
    from filtering import engine as fengine
    from adapter_linkedin import platform as li

    class FakeDecision:
        status = type("S", (), {"value": "pass"})()

        def to_dict(self):
            return {"status": "pass", "stage": "match", "reasons": []}

    monkeypatch.setattr(fengine, "filter_job", lambda job, source: FakeDecision())
    monkeypatch.setattr(old_srv, "filter_job", lambda job, source: FakeDecision())
    monkeypatch.setattr(li, "filter_job", lambda job, source: FakeDecision())

    old_res = asyncio.run(old_srv.api_filter_jobs(Req(job=dict(JOB))))
    new_res = li.filter_job_adapter(dict(JOB))  # синхронная функция адаптера
    assert old_res == new_res == {"success": True,
                                  "data": {"status": "pass", "stage": "match",
                                           "reasons": []}}


def test_upwork_tools_absent_in_linkedin_adapter():
    from adapter_linkedin import platform as li

    for name in ("upwork", "submit_proposal_adapter", "remote_ok_fetch_adapter",
                 "filter_job_decision"):
        assert not hasattr(li, name)