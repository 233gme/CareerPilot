#!/usr/bin/env python3
"""E2E runner — тонкий CLI-shim (T030).

Оркестрация — в CareerPilot Core (`careerpilot_core.fetch.run_fetch_cycle`,
`careerpilot_core.report.run_report_cycle`); store-операции только через store-layer.
Вход cron сохранён: `run_e2e.py fetch|report`. Платформенная специфика — в адаптерах.
"""
import argparse
import asyncio
import subprocess
import sys
from pathlib import Path

from filtering.config import resolve_config_dir

# Сохранено в namespace shim'а: потребители/тесты патчат run_e2e.write_run_report
# (cmd_report передаёт его в core как write_report).
from reporting import write_run_report

ROOT = Path(__file__).resolve().parents[1]


def _runs_dir() -> Path:
    return resolve_config_dir() / "runs"


def _browser_available() -> bool:
    try:
        r = subprocess.run(
            [sys.executable, str(ROOT / "scripts" / "ensure_opera.py")],
            capture_output=True, text=True, timeout=20,
        )
        return r.returncode == 0
    except Exception:
        return False


async def cmd_fetch(args) -> int:
    from careerpilot_core import fetch as core_fetch

    browser_ok = _browser_available()
    if not browser_ok:
        print("DEGRADED: Opera/CDP unavailable — browser tools will fail; "
              "remote boards still fetched.")
        print("  Run `uv run python scripts/ensure_opera.py` to start Opera "
              "with CDP :9222")
        if getattr(args, "notify", False):
            from notify import send_telegram

            send_telegram("CareerPilot: Opera CDP unavailable — browser tools "
                          "degraded; remote boards will still be fetched")
    await core_fetch.run_fetch_cycle(
        args.query, args.limit, browser_ok=browser_ok
    )
    print("\nNext: agent scores candidates, then run report.")
    return 0


def cmd_report(args) -> int:
    from careerpilot_core import report as core_report

    run_dir = Path(args.run_dir) if args.run_dir else None
    if run_dir is None:
        runs = sorted(_runs_dir().glob("*")) if _runs_dir().exists() else []
        if not runs:
            print("no runs found")
            return 1
        run_dir = runs[-1]
    return core_report.run_report_cycle(
        run_dir, write_report=write_run_report, notify=getattr(args, "notify", False)
    )


async def main() -> int:
    parser = argparse.ArgumentParser(description="CareerPilot E2E runner")
    sub = parser.add_subparsers(dest="command", required=True)
    fetch_p = sub.add_parser("fetch", help="fetch → dedup → hard filters → candidates")
    fetch_p.add_argument("--limit", type=int, default=5, help="jobs per browser source")
    fetch_p.add_argument("--query", default="backend", help="search query")
    report_p = sub.add_parser("report", help="resolve scored candidates → report")
    report_p.add_argument("--run-dir", default=None, help="run dir (default: latest)")
    report_p.add_argument(
        "--notify", action="store_true",
        help="send Telegram summary of the run after writing the report",
    )
    args = parser.parse_args()
    if args.command == "fetch":
        return await cmd_fetch(args)
    return cmd_report(args)


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))