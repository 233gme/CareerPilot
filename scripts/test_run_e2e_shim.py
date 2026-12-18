"""T030 (RED→GREEN): shim run_e2e сохраняет вход cron; адаптеры не зависят от старых
MCP-пакетов; поведение Upwork/LinkedIn сохранено (паритет-тесты T025); вызов через shim.
"""
import json
import subprocess
import sys
import types
from datetime import datetime
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "scripts"))


@pytest.fixture()
def cfg(tmp_path, monkeypatch):
    d = tmp_path / "cfg"
    (d / "runs").mkdir(parents=True)
    monkeypatch.setenv("CAREERPILOT_CONFIG_DIR", str(d))
    return d


def _seed_run(cfg, name="2026-12-16_10-00"):
    rd = cfg / "runs" / name
    rd.mkdir(parents=True, exist_ok=True)
    (rd / "candidates.json").write_text(json.dumps([{
        "job": {"url": "https://x/s1", "title": "t", "location": "Anywhere in the World"},
        "source": "upwork",
    }]))
    (rd / "summary.json").write_text(json.dumps({
        "started_at": datetime(2026, 12, 16, 10, 0).isoformat(),
        "query": "q",
        "summary": {"upwork": {"fetched": 1, "new": 1, "pass": 0, "skip": 0,
                               "pending": 0, "candidate": 1}},
    }))
    return rd


def test_shim_cmd_report_via_run_e2e(cfg, monkeypatch):
    import run_e2e

    rd = _seed_run(cfg)
    calls = []

    def fake_write(items, started_at):
        calls.append((len(items), started_at))
        return None

    monkeypatch.setattr(run_e2e, "write_run_report", fake_write)
    args = types.SimpleNamespace(run_dir=str(rd), notify=False)
    assert run_e2e.cmd_report(args) == 0
    assert calls == [(0, datetime(2026, 12, 16, 10, 0))]


def test_shim_cmd_fetch_degraded_runs_sources(cfg, monkeypatch):
    import run_e2e
    from adapter_linkedin import platform as li
    from adapter_upwork import platform as up

    monkeypatch.setattr(run_e2e, "_browser_available", lambda: False)

    async def ok_ro(limit=50, tags=None):
        return [{"url": "https://x/shim", "title": "shim"}]

    async def ok_wwr(limit=50, category=None):
        return []

    monkeypatch.setattr(up, "remote_ok_fetch_adapter", ok_ro)
    monkeypatch.setattr(up, "weworkremotely_fetch_adapter", ok_wwr)
    monkeypatch.setattr(li, "search_jobs_direct_adapter",
                          lambda req: (_ for _ in ()).throw(AssertionError("no browser")))

    import argparse
    args = argparse.Namespace(query="q", limit=5, notify=False)
    import asyncio
    assert asyncio.run(run_e2e.cmd_fetch(args)) == 0
    runs = sorted((cfg / "runs").glob("*"))
    assert runs and (runs[-1] / "candidates.json").exists()


def test_adapters_import_without_old_mcp_packages():
    """Адаптеры и их tools не требуют старых MCP-пакетов (T030; T046-обновление).

    До T042 legacy-пакеты присутствуют — independence доказывается import-блоком;
    после T042 legacy-пакетов нет — дополнительно проверяется чистый импорт
    адаптеров без блокировки (архитектура после удаления).
    """
    code = (
        "import sys, importlib.abc\n"
        "class Block(importlib.abc.MetaPathFinder):\n"
        "    def find_spec(self, name, path=None, target=None):\n"
        "        if name.split('.')[0] in ('upwork_mcp', 'linkedin_mcp'):\n"
        "            raise ImportError('old mcp package blocked: ' + name)\n"
        "        return None\n"
        "sys.meta_path.insert(0, Block())\n"
        "import adapter_upwork.platform, adapter_upwork.tools.jobs\n"
        "import adapter_linkedin.platform, adapter_linkedin.tools.jobs\n"
        "print('OK')\n"
    )
    r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                       timeout=120)
    assert r.returncode == 0, r.stderr[-800:]
    assert "OK" in r.stdout

    legacy_present = (REPO / "packages" / "upwork-mcp").exists() or \
        (REPO / "packages" / "linkedin-mcp").exists()
    if not legacy_present:
        # Пост-T042: legacy-пакеты удалены; адаптеры импортируются без блокировки.
        code2 = (
            "import adapter_upwork.platform, adapter_upwork.tools.jobs\n"
            "import adapter_linkedin.platform, adapter_linkedin.tools.jobs\n"
            "print('OK')\n"
        )
        r2 = subprocess.run([sys.executable, "-c", code2], capture_output=True,
                            text=True, timeout=120)
        assert r2.returncode == 0, r2.stderr[-800:]
        assert "OK" in r2.stdout


def test_adapter_sources_have_no_old_mcp_imports():
    for pkg, old in (("adapter-upwork", "upwork_mcp"), ("adapter-linkedin", "linkedin_mcp")):
        src_dir = REPO / "packages" / pkg / "src"
        for py in src_dir.rglob("*.py"):
            text = py.read_text(encoding="utf-8")
            assert f"import {old}" not in text and f"from {old}" not in text, py
    # T046: проверка валидна и до, и после удаления legacy-пакетов (grep по src
    # адаптеров); отсутствие самих legacy-каталогов после T042 фиксируется в
    # test_legacy_scope_known_or_absent_post_t042 (store-layer-скан).


def test_mcp_parity_still_green():
    """Регресс MCP-инструментов после переноса импортов — паритет-тесты T024."""
    import asyncio
    from careerpilot_mcp import server as srv

    names = {t.name for t in asyncio.run(srv.mcp.list_tools())}
    assert len(names) == 19