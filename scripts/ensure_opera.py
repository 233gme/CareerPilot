"""Ensure Opera is running with CDP on :9222 (auto-recovery).

Used by the cron run and by `run_e2e.py fetch`. When the debug port is
dead, Opera is quit gracefully and relaunched with
--remote-debugging-port=9222 using the DEFAULT profile (cookies, logins
and Opera VPN rules survive the restart). Exit 0 when CDP answers, 1 when
it is still dead after the restart attempt — callers then switch to the
degraded fetch (sources without a browser).
"""

from __future__ import annotations

import subprocess
import time
import urllib.request

CDP_URL = "http://127.0.0.1:9222/json/version"
OPERA_BIN = "/Applications/Opera.app/Contents/MacOS/Opera"


def cdp_alive(timeout: float = 3) -> bool:
    try:
        with urllib.request.urlopen(CDP_URL, timeout=timeout) as resp:
            return resp.status == 200
    except Exception:
        return False


def _opera_running() -> bool:
    return subprocess.run(["pgrep", "-x", "Opera"], capture_output=True).returncode == 0


def restart_opera(wait: float = 45) -> bool:
    """Quit Opera if needed, relaunch with CDP, wait until :9222 answers."""
    if _opera_running():
        subprocess.run(
            ["osascript", "-e", 'tell application "Opera" to quit'],
            capture_output=True, timeout=15,
        )
        for _ in range(15):
            if not _opera_running():
                break
            time.sleep(1)
        else:
            subprocess.run(["pkill", "-x", "Opera"], capture_output=True)
            time.sleep(2)
    subprocess.Popen(
        [OPERA_BIN, "--remote-debugging-port=9222"],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        start_new_session=True,
    )
    deadline = time.time() + wait
    while time.time() < deadline:
        if cdp_alive():
            return True
        time.sleep(2)
    return cdp_alive()


def main() -> int:
    if cdp_alive():
        print("opera-cdp: alive")
        return 0
    print("opera-cdp: dead, restarting Opera with CDP...")
    ok = restart_opera()
    print(f"opera-cdp: {'alive after restart' if ok else 'STILL DEAD'}")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())