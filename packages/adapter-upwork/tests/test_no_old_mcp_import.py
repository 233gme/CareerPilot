"""T030: адаптеры импортируются БЕЗ старых MCP-пакетов (upwork_mcp/linkedin_mcp
заблокированы в meta_path) — единственный источник платформенной реализации в адаптерах."""
import subprocess
import sys
from pathlib import Path

import importlib.util

import pytest

REPO = Path(__file__).resolve().parents[3]

_BLOCK = (
    "import sys\n"
    "BLOCKED = {'upwork_mcp', 'linkedin_mcp'}\n"
    "class Blocker:\n"
    "    def find_spec(self, name, path=None, target=None):\n"
    "        if name.split('.')[0] in BLOCKED:\n"
    "            raise ImportError('blocked old MCP package: ' + name)\n"
    "        return None\n"
    "sys.meta_path.insert(0, Blocker())\n"
)


def test_adapter_upwork_imports_without_old_mcp():
    code = _BLOCK + (
        "import adapter_upwork.platform\n"
        "assert 'upwork_mcp' not in sys.modules\n"
        "assert 'linkedin_mcp' not in sys.modules\n"
        "print('OK')\n"
    )
    r = subprocess.run([sys.executable, "-c", code], capture_output=True,
                       text=True, cwd=REPO)
    assert r.returncode == 0, r.stderr


def test_adapter_linkedin_imports_without_old_mcp():
    code = _BLOCK + (
        "import adapter_linkedin.platform\n"
        "assert 'upwork_mcp' not in sys.modules\n"
        "assert 'linkedin_mcp' not in sys.modules\n"
        "print('OK')\n"
    )
    r = subprocess.run([sys.executable, "-c", code], capture_output=True,
                       text=True, cwd=REPO)
    assert r.returncode == 0, r.stderr


def test_unified_mcp_server_imports_without_old_mcp():
    code = _BLOCK + (
        "import careerpilot_mcp.server\n"
        "assert 'upwork_mcp' not in sys.modules\n"
        "assert 'linkedin_mcp' not in sys.modules\n"
        "print('OK')\n"
    )
    r = subprocess.run([sys.executable, "-c", code], capture_output=True,
                       text=True, cwd=REPO)
    assert r.returncode == 0, r.stderr


@pytest.mark.skipif(
    importlib.util.find_spec("upwork_mcp") is None
    and importlib.util.find_spec("linkedin_mcp") is None,
    reason="legacy mcp shims not installed (post-T046 workspace exclusion / T042)",
)
def test_old_mcp_packages_still_importable_via_shims():
    """Старые пути сохранены как re-export shim'и (миграционное окно до T042)."""
    code = (
        "import upwork_mcp.tools.jobs, upwork_mcp.browser.client\n"
        "import linkedin_mcp.tools.jobs\n"
        "from upwork_mcp.tools.jobs import search_jobs\n"
        "from linkedin_mcp.tools.jobs import search_jobs_paginated\n"
        "import adapter_upwork, adapter_linkedin\n"
        "assert search_jobs is adapter_upwork.tools.jobs.search_jobs\n"
        "assert search_jobs_paginated is "
        "adapter_linkedin.tools.jobs.search_jobs_paginated\n"
        "print('OK')\n"
    )
    r = subprocess.run([sys.executable, "-c", code], capture_output=True,
                       text=True, cwd=REPO)
    assert r.returncode == 0, r.stderr