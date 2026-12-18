"""Ensure Opera is running with CDP on :9222 (auto-recovery).

Used by the cron run and by `run_e2e.py fetch`. When the debug port is
dead, Opera is quit gracefully and relaunched with
--remote-debugging-port=9222 using the DEFAULT profile (cookies, logins
and Opera VPN rules survive the restart). Exit 0 when CDP answers, 1 when
it is still dead after the restart attempt — callers then switch to the
degraded fetch (sources without a browser).
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.request

CDP_URL = "http://127.0.0.1:9222/json/version"
OPERA_BIN = "/Applications/Opera.app/Contents/MacOS/Opera"
# Record of the Opera instance CareerPilot actually launched (ownership proof
# for lifecycle down). Path overridable for isolated tests.
RECORD_PATH = os.environ.get(
    "CAREERPILOT_OPERA_RECORD",
    os.path.join(tempfile.gettempdir(), "careerpilot-opera-instance"),
)


def cdp_alive(timeout: float = 3) -> bool:
    try:
        with urllib.request.urlopen(CDP_URL, timeout=timeout) as resp:
            return resp.status == 200
    except Exception:
        return False


def _cdp_listener_pids(port: int = 9222) -> list[int]:
    """Pid процессов в состоянии TCP LISTEN на CDP-порту (не ESTABLISHED)."""
    r = subprocess.run(["lsof", "-nP", "-t", "-iTCP:%d" % port, "-sTCP:LISTEN"],
                       capture_output=True, text=True)
    return [int(p) for p in r.stdout.split()]


def _process_looks_like_cdp_opera(pid: int, port: int = 9222) -> bool:
    """Процесс запущен ИЗ Opera-бинаря CareerPilot и имеет CDP-флаг?

    Исполняемый файл проверяется по реальному exe-пути из KERN_PROCARGS2
    (kernel-provided, НЕ argv[0] — argv[0] подделывается через exec -a; на macOS
    `ps -o comm` тоже отдаёт argv[0], поэтому comm не используется), полученным
    через scripts/proc_check.py (mode `exe`). Токен --remote-debugging-port=<port>
    проверяется по полной командной строке. Наличие только аргумента НЕ является
    доказательством: процесс с подменённым argv[0] отклоняется.
    """
    script = os.path.join(os.path.dirname(os.path.abspath(__file__)), "proc_check.py")
    r = subprocess.run([sys.executable, script, "exe", str(pid)],
                       capture_output=True, text=True)
    if r.returncode != 0:
        return False
    try:
        exe = json.loads(r.stdout)
    except ValueError:
        return False
    if exe != OPERA_BIN:
        return False
    cmd = subprocess.run(["ps", "-p", str(pid), "-o", "command="],
                         capture_output=True, text=True)
    return f"--remote-debugging-port={port}" in cmd.stdout.split()


def _record_instance(pid: int, port: int = 9222) -> None:
    """Persist ownership proof: pid + process start time + port.

    Ownership доказывается ТОЛЬКО связкой: единственный listener CDP-порта ==
    pid, который вернул наш subprocess.Popen при фактическом запуске Opera
    (плюс argv этого процесса == Opera-бинарь с CDP-флагом). lsof/порт/argv/
    pid по отдельности доказательством НЕ являются: если CDP слушает чужой
    экземпляр (пользовательский Opera, делегирование single-instance), несколько
    pid или наш процесс не listener — record НЕ создаётся и `down` остановку
    запрещает. Атомарная запись: временный файл в том же каталоге + fsync +
    os.replace (никогда не видно частичного/повреждённого record); права 0600;
    временный файл удаляется при ошибке. lstart делает record непригодным после
    PID reuse.
    """
    listeners = _cdp_listener_pids(port)
    if listeners != [pid] or not _process_looks_like_cdp_opera(pid, port):
        print(f"opera: ownership not proven (listeners={listeners}, launched pid={pid})"
              " — ownership record NOT written")
        return
    lstart = subprocess.run(
        ["ps", "-p", str(pid), "-o", "lstart="], capture_output=True, text=True
    ).stdout.strip()
    content = (
        f"pid={pid}\n"
        f"lstart={lstart}\n"
        f"port={port}\n"
        f"launched_at={time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())}\n"
    )
    directory = os.path.dirname(RECORD_PATH) or "."
    fd, tmp = tempfile.mkstemp(dir=directory, prefix=".careerpilot-opera-instance.")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(content)
            fh.flush()
            os.fsync(fh.fileno())
        os.chmod(tmp, 0o600)
        os.replace(tmp, RECORD_PATH)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def restart_opera(wait: float = 45) -> bool:
    """Собственный CDP-экземпляр: сначала проверка CDP; если мёртв — запуск
    своего экземпляра БЕЗ воздействия на уже работающие процессы (никаких
    quit/pkill/osascript). Ownership record создаётся только если связку
    ownership можно доказать (_record_instance): чужой CDP-listener не
    присваивается, при недоказуемости record не создаётся и остановка
    неизвестного экземпляра запрещена."""
    if cdp_alive():
        return True
    proc = subprocess.Popen(
        [OPERA_BIN, "--remote-debugging-port=9222"],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        start_new_session=True,
    )
    deadline = time.time() + wait
    while time.time() < deadline:
        if cdp_alive():
            _record_instance(proc.pid)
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