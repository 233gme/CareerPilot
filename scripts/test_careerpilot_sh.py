"""Tests for scripts/careerpilot.sh (F1-fix 2026-12-17).

Покрывает: синтаксис; отсутствие исполняемых ссылок на удалённые legacy MCP;
идемпотентный start единого MCP в изолированной среде; status; port-precise
остановку (production MCP не затрагивается); readiness-timeout при занятом
не-MCP порте; вход *.sh в область privacy-чекера (F2 pin).
"""

import json
import os
import shlex
import shutil
import socket
import subprocess
import sys
import time
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
SCRIPT = REPO / "scripts" / "careerpilot.sh"
CHECKER = REPO / "scripts" / "check_privacy.sh"

FAKE_EMAIL = "privacy-fixture" + "sh@" + "example.org"


def _port_free(port: int) -> bool:
    with socket.socket() as s:
        return s.connect_ex(("127.0.0.1", port)) != 0


def _cdp_up() -> bool:
    r = subprocess.run(["curl", "-s", "-m", "3", "-o", "/dev/null",
                        "http://127.0.0.1:9222/json/version"], check=False)
    return r.returncode == 0


def _mcp_code(port: int) -> str:
    r = subprocess.run(["curl", "-s", "-m", "2", "-o", "/dev/null", "-w", "%{http_code}",
                        f"http://127.0.0.1:{port}/mcp"], capture_output=True, text=True, check=False)
    return r.stdout.strip()


def test_bash_syntax():
    r = subprocess.run(["bash", "-n", str(SCRIPT)], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr


def test_no_legacy_executable_refs():
    text = SCRIPT.read_text(encoding="utf-8")
    for stale in ("-m upwork_mcp.server", "linkedin-mcp/src/server.py",
                  'pkill -f "upwork_mcp', 'pkill -f "linkedin-mcp'):
        assert stale not in text, stale


def test_privacy_scope_includes_sh(tmp_path):
    """F2 pin: tracked shell-скрипты входят в область privacy-чекера."""
    repo = tmp_path / "repo"
    (repo / "scripts").mkdir(parents=True)
    (repo / "scripts" / "check_privacy.sh").write_text(CHECKER.read_text(encoding="utf-8"), encoding="utf-8")
    (repo / "scripts" / "leak.sh").write_text(f"# contact {FAKE_EMAIL}\n", encoding="utf-8")
    for cmd in (["git", "init", "-q"],
                ["git", "config", "user.email", "fixture@example.org"],
                ["git", "config", "user.name", "Fixture"],
                ["git", "add", "-A"],
                ["git", "commit", "-qm", "init"]):
        subprocess.run(cmd, cwd=repo, check=True, capture_output=True)
    r = subprocess.run(["bash", str(repo / "scripts" / "check_privacy.sh")],
                       cwd=repo, capture_output=True, text=True)
    assert r.returncode == 1, r.stdout
    assert "cat=email" in r.stdout and "leak.sh" in r.stdout
    assert FAKE_EMAIL not in r.stdout  # значения не печатаются


@pytest.mark.skipif(not _cdp_up(), reason="Opera CDP :9222 down (functional start needs it)")
def test_start_idempotent_status_and_port_precise_stop(tmp_path):
    env = dict(os.environ,
               CAREERPILOT_MCP_PORT="8945",
               CAREERPILOT_CONFIG_DIR=str(tmp_path),
               CAREERPILOT_MCP_READINESS_TIMEOUT="40")
    assert _port_free(8945)
    r = subprocess.run(["bash", str(SCRIPT), "start"], capture_output=True, text=True,
                       env=env, timeout=120)
    assert r.returncode == 0, r.stdout + r.stderr
    assert _mcp_code(8945) in ("200", "405", "406"), _mcp_code(8945)
    pid1 = subprocess.run(["lsof", "-ti", "tcp:8945"], capture_output=True, text=True).stdout.split()

    # повторный start не создаёт второй экземпляр
    r2 = subprocess.run(["bash", str(SCRIPT), "start"], capture_output=True, text=True,
                        env=env, timeout=60)
    assert r2.returncode == 0, r2.stdout
    assert "already running" in r2.stdout
    pid2 = subprocess.run(["lsof", "-ti", "tcp:8945"], capture_output=True, text=True).stdout.split()
    assert pid1 == pid2 and pid1, (pid1, pid2)

    # status показывает UP на тестовом порту
    r3 = subprocess.run(["bash", str(SCRIPT), "status"], capture_output=True, text=True,
                        env=env, timeout=60)
    assert "careerpilot-mcp: UP (:8945)" in r3.stdout, r3.stdout

    # остановка по порту (механика cmd_stop): тестовый экземпляр вниз,
    # production MCP :8933 продолжает работать
    prod_before = subprocess.run(["lsof", "-ti", "tcp:8933"], capture_output=True, text=True).stdout.split()
    subprocess.run(["kill", *pid1], check=False)
    for _ in range(20):
        if _port_free(8945):
            break
        time.sleep(0.5)
    assert _port_free(8945)
    prod_after = subprocess.run(["lsof", "-ti", "tcp:8933"], capture_output=True, text=True).stdout.split()
    assert prod_before == prod_after and prod_after, (prod_before, prod_after)


def test_readiness_timeout_when_port_not_mcp(tmp_path):
    # Занятой не-MCP порт: слушающий сокет без HTTP-ответа (curl таймаут →
    # код 000 → readiness не пройден); детерминированнее, чем http.server.
    blocker = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    blocker.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    blocker.bind(("127.0.0.1", 8946))
    blocker.listen(1)
    try:
        env = dict(os.environ,
                   CAREERPILOT_MCP_PORT="8946",
                   CAREERPILOT_CONFIG_DIR=str(tmp_path),
                   CAREERPILOT_MCP_READINESS_TIMEOUT="3")
        r = subprocess.run(["bash", str(SCRIPT), "start"], capture_output=True, text=True,
                           env=env, timeout=60)
        assert r.returncode == 1
        assert "readiness timeout" in r.stdout
    finally:
        blocker.close()


def test_invalid_port_guard_empty_and_non_numeric():
    """Нечисловой/внедиапазонный MCP_PORT не доходит до lsof: FATAL до действий.

    Пустое значение через env недостижимо как "пустой MCP_PORT": bash `${VAR:-8933}`
    подставляет default для пустой строки, поэтому "" эквивалентно отсутствию env
    (проверяется отдельно: status с "" показывает :8933).
    """
    for bad in ("abc", "0", "70000"):
        env = dict(os.environ, CAREERPILOT_MCP_PORT=bad)
        r = subprocess.run(["bash", str(SCRIPT), "stop"], capture_output=True, text=True,
                           env=env, timeout=30)
        assert r.returncode == 1, (bad, r.stdout)
        assert "FATAL" in r.stdout, (bad, r.stdout)
        assert "unacceptable port specification" not in r.stdout + r.stderr, bad
    # status с невалидным портом также FATAL (без probe/lsof)
    env = dict(os.environ, CAREERPILOT_MCP_PORT="abc")
    r = subprocess.run(["bash", str(SCRIPT), "status"], capture_output=True, text=True,
                       env=env, timeout=30)
    assert r.returncode == 1 and "FATAL" in r.stdout
    # пустое значение env = default 8933 (read-only probe, без действий)
    env = dict(os.environ, CAREERPILOT_MCP_PORT="")
    r = subprocess.run(["bash", str(SCRIPT), "status"], capture_output=True, text=True,
                       env=env, timeout=60)
    assert r.returncode == 0 and ":8933" in r.stdout, r.stdout


def test_default_port_8933_in_status():
    """Без CAREERPILOT_MCP_PORT default 8933 используется (read-only probe)."""
    env = {k: v for k, v in os.environ.items() if k != "CAREERPILOT_MCP_PORT"}
    r = subprocess.run(["bash", str(SCRIPT), "status"], capture_output=True, text=True,
                       env=env, timeout=60)
    assert ":8933" in r.stdout, r.stdout


def test_stop_refuses_non_mcp_listener():
    """Порт занят посторонним процессом — stop отказывается killing'ать его."""
    dummy = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    dummy.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    dummy.bind(("127.0.0.1", 8947))
    dummy.listen(1)
    try:
        env = dict(os.environ, CAREERPILOT_MCP_PORT="8947")
        r = subprocess.run(["bash", str(SCRIPT), "stop"], capture_output=True, text=True,
                           env=env, timeout=30)
        assert r.returncode == 0, r.stdout
        assert "refusing to kill" in r.stdout, r.stdout
        # посторонний слушатель жив
        with socket.create_connection(("127.0.0.1", 8947), timeout=2):
            pass
    finally:
        dummy.close()


@pytest.mark.skipif(not _cdp_up(), reason="Opera CDP :9222 down (functional start needs it)")
def test_stop_stops_only_confirmed_unified_mcp(tmp_path):
    """start+stop на изолированном порту: останавливается только подтверждённый MCP."""
    env = dict(os.environ,
               CAREERPILOT_MCP_PORT="8948",
               CAREERPILOT_CONFIG_DIR=str(tmp_path),
               CAREERPILOT_MCP_READINESS_TIMEOUT="40")
    r = subprocess.run(["bash", str(SCRIPT), "start"], capture_output=True, text=True,
                       env=env, timeout=120)
    assert r.returncode == 0, r.stdout
    assert _mcp_code(8948) in ("200", "405", "406")
    prod_before = subprocess.run(["lsof", "-ti", "tcp:8933"], capture_output=True, text=True).stdout.split()
    r2 = subprocess.run(["bash", str(SCRIPT), "stop"], capture_output=True, text=True,
                        env=env, timeout=60)
    assert r2.returncode == 0, r2.stdout
    assert "stopped" in r2.stdout, r2.stdout
    for _ in range(20):
        if _port_free(8948):
            break
        time.sleep(0.5)
    assert _port_free(8948)
    prod_after = subprocess.run(["lsof", "-ti", "tcp:8933"], capture_output=True, text=True).stdout.split()
    assert prod_before == prod_after and prod_after, (prod_before, prod_after)
    # ни дочерний MCP, ни родитель uv не остаются после точечной остановки
    left = subprocess.run(["pgrep", "-f", "careerpilot_mcp.server --http --port 8948"],
                          capture_output=True, text=True).stdout.split()
    assert left == [], left


# ---------- Opera ownership record ----------

LISTENER_SRC = (
    "import os, socket, time\n"
    "s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)\n"
    "s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)\n"
    "s.bind(('127.0.0.1', int(os.environ['CP_LISTEN_PORT'])))\n"
    "s.listen(5)\n"
    "time.sleep(300)\n"
)
OPERA_SH = REPO / "scripts" / "lifecycle" / "opera.sh"


def _spawn_listener(tmp_path: Path, port: int, extra_args=()):
    script = tmp_path / "listener.py"
    script.write_text(LISTENER_SRC, encoding="utf-8")
    env = dict(os.environ, CP_LISTEN_PORT=str(port))
    return subprocess.Popen([sys.executable, str(script), *extra_args], env=env,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def _lstart(pid: int) -> str:
    return subprocess.run(["ps", "-p", str(pid), "-o", "lstart="],
                          capture_output=True, text=True).stdout.strip()


def _write_record(path: Path, pid: int, port: int, lstart: str | None = None):
    path.write_text(
        f"pid={pid}\nlstart={lstart if lstart is not None else _lstart(pid)}\n"
        f"port={port}\nlaunched_at=test\n",
        encoding="utf-8",
    )


def _opera_down(port: int, record: Path, extra_env: dict | None = None):
    env = dict(os.environ,
               CAREERPILOT_CDP_PORT=str(port),
               CAREERPILOT_OPERA_RECORD=str(record))
    if extra_env:
        env.update(extra_env)
    return subprocess.run(["bash", str(OPERA_SH), "down"], capture_output=True, text=True,
                          env=env, timeout=60)


def test_opera_down_no_record_refuses(tmp_path):
    rec = tmp_path / "absent-record"
    listener = _spawn_listener(tmp_path, 8953, ["--remote-debugging-port=8953"])
    try:
        r = _opera_down(8953, rec)
        assert r.returncode == 0 and "refusing to stop" in r.stdout, r.stdout
        assert listener.poll() is None
    finally:
        listener.terminate()
        listener.wait(timeout=10)


def test_opera_down_stops_confirmed_instance(tmp_path):
    rec = tmp_path / "record"
    listener = _spawn_listener(tmp_path, 8953, ["--remote-debugging-port=8953"])
    try:
        time.sleep(0.7)
        _write_record(rec, listener.pid, 8953)
        # изолированный тест: " Opera-бинарь" = тестовый интерпретатор
        r = _opera_down(8953, rec, {"CAREERPILOT_OPERA_BIN": sys.executable})
        assert r.returncode == 0 and "stopped" in r.stdout, r.stdout
        for _ in range(20):
            if _port_free(8953):
                break
            time.sleep(0.5)
        assert _port_free(8953)
        assert not rec.exists(), "record должен удаляться после остановки"
    finally:
        listener.terminate()
        listener.wait(timeout=10)


def test_opera_down_record_pid_mismatch_refuses(tmp_path):
    rec = tmp_path / "record"
    listener = _spawn_listener(tmp_path, 8953, ["--remote-debugging-port=8953"])
    try:
        time.sleep(0.7)
        # record указывает на другой (живой) pid — не на listener
        _write_record(rec, os.getpid(), 8953)
        r = _opera_down(8953, rec)
        assert r.returncode == 1 and "refusing to stop" in r.stdout, r.stdout
        assert listener.poll() is None
    finally:
        listener.terminate()
        listener.wait(timeout=10)


def test_opera_down_stale_record_pid_reuse_refuses(tmp_path):
    rec = tmp_path / "record"
    listener = _spawn_listener(tmp_path, 8953, ["--remote-debugging-port=8953"])
    try:
        time.sleep(0.7)
        # record с pid pytest-процесса, но чужим временем запуска (PID reuse)
        _write_record(rec, os.getpid(), 8953, lstart="Wed Dec 31 23:59:59 1997")
        r = _opera_down(8953, rec)
        assert r.returncode == 1 and "start time mismatch" in r.stdout, r.stdout
        assert listener.poll() is None
    finally:
        listener.terminate()
        listener.wait(timeout=10)


def test_opera_down_record_port_mismatch_refuses(tmp_path):
    rec = tmp_path / "record"
    listener = _spawn_listener(tmp_path, 8953, ["--remote-debugging-port=8953"])
    try:
        time.sleep(0.7)
        _write_record(rec, listener.pid, 9999)
        r = _opera_down(8953, rec)
        assert r.returncode == 1 and "refusing to stop" in r.stdout, r.stdout
        assert listener.poll() is None
    finally:
        listener.terminate()
        listener.wait(timeout=10)


# ---------- MCP argv identification ----------

def test_mcp_stop_refuses_substring_arg(tmp_path):
    """Подстрока модуля внутри аргумента — не совпадение элемента: отказ."""
    listener = _spawn_listener(tmp_path, 8954, ["not-careerpilot_mcp.server"])
    try:
        time.sleep(0.7)
        env = dict(os.environ, CAREERPILOT_MCP_PORT="8954")
        r = subprocess.run(["bash", str(SCRIPT), "stop"], capture_output=True, text=True,
                           env=env, timeout=30)
        assert r.returncode == 0 and "refusing to kill" in r.stdout, r.stdout
        assert listener.poll() is None
    finally:
        listener.terminate()
        listener.wait(timeout=10)


def test_mcp_stop_refuses_args_with_spaces(tmp_path):
    listener = _spawn_listener(tmp_path, 8954, ["a b c", "career pilot mcp server"])
    try:
        time.sleep(0.7)
        env = dict(os.environ, CAREERPILOT_MCP_PORT="8954")
        r = subprocess.run(["bash", str(SCRIPT), "stop"], capture_output=True, text=True,
                           env=env, timeout=30)
        assert r.returncode == 0 and "refusing to kill" in r.stdout, r.stdout
        assert listener.poll() is None
    finally:
        listener.terminate()
        listener.wait(timeout=10)


def test_mcp_stop_refuses_wrong_arg_order(tmp_path):
    """Реальный MCP с переставленными аргументами: структура не совпадает — отказ."""
    proc = subprocess.Popen(
        [sys.executable, "-m", "careerpilot_mcp.server", "--port", "8955", "--http"],
        env=dict(os.environ, CAREERPILOT_CONFIG_DIR=str(tmp_path)),
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(40):
            if _mcp_code(8955) in ("200", "405", "406"):
                break
            time.sleep(0.5)
        env = dict(os.environ, CAREERPILOT_MCP_PORT="8955")
        r = subprocess.run(["bash", str(SCRIPT), "stop"], capture_output=True, text=True,
                           env=env, timeout=30)
        assert r.returncode == 0 and "refusing to kill" in r.stdout, r.stdout
        assert proc.poll() is None, "чужой порядок аргументов — процесс не трогаем"
    finally:
        proc.terminate()
        proc.wait(timeout=10)


LIFECYCLE = REPO / "scripts" / "lifecycle.sh"
LIFECYCLE_CONF = REPO / "scripts" / "lifecycle.conf"


def test_careerpilot_sh_has_no_external_app_refs():
    """Управление MCP не зашивает Opera/Hermes/другие внешние приложения."""
    text = SCRIPT.read_text(encoding="utf-8")
    for token in ("osascript", "ensure_opera", "hermes cron", "pgrep -x Opera",
                  "CAREERPILOT_SKIP_OPERA", "CAREERPILOT_SKIP_CRON"):
        assert token not in text, token


def test_lifecycle_conf_and_components_exist():
    conf = LIFECYCLE_CONF.read_text(encoding="utf-8")
    assert "COMPONENTS=" in conf
    assert "JOB_ID" not in conf  # специфичная конфигурация — в cron.conf
    cron_conf = (REPO / "scripts" / "lifecycle" / "cron.conf").read_text(encoding="utf-8")
    assert "JOB_ID=" in cron_conf
    for name in ("opera", "cron"):
        comp = REPO / "scripts" / "lifecycle" / f"{name}.sh"
        assert comp.exists(), comp
        r = subprocess.run(["bash", "-n", str(comp)], capture_output=True, text=True)
        assert r.returncode == 0, r.stderr


def test_lifecycle_status_is_readonly():
    """lifecycle.sh status — read-only проверки компонентов (probe/list)."""
    r = subprocess.run(["bash", str(LIFECYCLE), "status"], capture_output=True, text=True,
                       timeout=60)
    assert r.returncode == 0, r.stdout
    assert "opera-cdp:" in r.stdout and "90a786702564" in r.stdout


def test_lifecycle_unknown_component_rc1():
    r = subprocess.run(["bash", str(LIFECYCLE), "status", "nosuchcomponent"],
                       capture_output=True, text=True, timeout=30)
    assert r.returncode == 1
    assert "not found" in r.stdout


# ---------- proc_check parser / TOCTOU / record atomicity ----------

import importlib.util


def _load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


PROC_CHECK = _load_module("proc_check_mod", REPO / "scripts" / "proc_check.py")


def _buf(argc: int, exe: str, args: list[str], padding: int = 0) -> bytes:
    data = argc.to_bytes(4, "little") + exe.encode() + b"\0"
    data += b"\0" * padding
    for a in args:
        data += a.encode() + b"\0"
    return data


def test_parse_procargs2_preserves_empty_args():
    b = _buf(4, "/x/python", ["/x/python", "-c", "", "tail"], padding=4)
    exe, args = PROC_CHECK.parse_procargs2(b)
    assert exe == "/x/python"
    assert args == ["/x/python", "-c", "", "tail"]


def test_parse_procargs2_empty_arg_first_argv_position():
    b = _buf(3, "/x/py", ["/x/py", "", "z"], padding=0)
    exe, args = PROC_CHECK.parse_procargs2(b)
    assert exe == "/x/py"
    assert args == ["/x/py", "", "z"]


def test_parse_procargs2_exe_is_kernel_path_not_argv0():
    """exe-поле = реальный исполняемый файл (kernel), а не argv[0]."""
    b = _buf(2, "/real/python", ["/spoofed/argv0", "-c"])
    exe, args = PROC_CHECK.parse_procargs2(b)
    assert exe == "/real/python"
    assert args[0] == "/spoofed/argv0"


def test_proc_check_exe_mode_real_process():
    r = subprocess.run([sys.executable, str(REPO / "scripts" / "proc_check.py"),
                        "exe", str(os.getpid())], capture_output=True, text=True, timeout=30)
    assert r.returncode == 0
    import json as _json
    assert _json.loads(r.stdout) == sys.executable


def test_parse_procargs2_truncated_raises():
    b = _buf(3, "/x/py", ["/x/py", "-c"])[:-1]  # убран завершающий NUL
    with pytest.raises(ValueError):
        PROC_CHECK.parse_procargs2(b)


def test_parse_procargs2_bad_argc_raises():
    with pytest.raises(ValueError):
        PROC_CHECK.parse_procargs2(_buf(0, "/x", []))
    with pytest.raises(ValueError):
        PROC_CHECK.parse_procargs2(b"\x01\x00\x00\x00")  # argc=1 без строк


def test_argv_of_real_process_empty_arg():
    proc = subprocess.Popen(
        [sys.executable, "-c", "import time; time.sleep(30)", "", "x"],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        time.sleep(0.5)
        argv = PROC_CHECK.argv_of(proc.pid)
        assert "" in argv and argv[-1] == "x"
    finally:
        proc.terminate()
        proc.wait(timeout=10)


def test_check_mcp_rejects_empty_arg(monkeypatch):
    base = [sys.executable, "-m", "careerpilot_mcp.server", "--http", "--port", "8956"]
    monkeypatch.setattr(PROC_CHECK, "exe_of", lambda pid: sys.executable)
    monkeypatch.setattr(PROC_CHECK, "argv_of", lambda pid: base + [""])
    monkeypatch.setattr(PROC_CHECK, "listens", lambda pid, port: True)
    assert PROC_CHECK.check_mcp(1, 8956) == 1, "empty trailing arg must fail identification"
    monkeypatch.setattr(PROC_CHECK, "argv_of", lambda pid: [sys.executable, "", *base[1:]])
    assert PROC_CHECK.check_mcp(1, 8956) == 1
    monkeypatch.setattr(PROC_CHECK, "argv_of", lambda pid: list(base))
    assert PROC_CHECK.check_mcp(1, 8956) == 0


def test_check_mcp_wrong_exe_rejected(monkeypatch):
    """Поддельный argv, но чужой kernel executable path → идентификация отклонена."""
    base = [sys.executable, "-m", "careerpilot_mcp.server", "--http", "--port", "8956"]
    monkeypatch.setattr(PROC_CHECK, "argv_of", lambda pid: list(base))
    monkeypatch.setattr(PROC_CHECK, "listens", lambda pid, port: True)
    monkeypatch.setattr(PROC_CHECK, "exe_of", lambda pid: "/some/other/python")
    assert PROC_CHECK.check_mcp(1, 8956) == 1
    monkeypatch.setattr(PROC_CHECK, "exe_of", lambda pid: sys.executable)
    assert PROC_CHECK.check_mcp(1, 8956) == 0


def test_listens_ignores_established_connection():
    """TCP ESTABLISHED не определяется как LISTEN (владение портом)."""
    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server.bind(("127.0.0.1", 0))
    server.listen(1)
    port = server.getsockname()[1]
    client = socket.create_connection(server.getsockname(), timeout=5)
    try:
        assert PROC_CHECK.listens(os.getpid(), port) is True
        child = subprocess.Popen(
            [sys.executable, "-c",
             "import socket, time; s = socket.create_connection(('127.0.0.1', %d)); time.sleep(30)" % port],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            time.sleep(0.7)
            assert PROC_CHECK.listens(child.pid, port) is False, \
                "ESTABLISHED-клиент не должен считаться владельцем порта"
        finally:
            child.terminate()
            child.wait(timeout=10)
    finally:
        client.close()
        server.close()


def test_ensure_opera_no_global_kill():
    text = (REPO / "scripts" / "ensure_opera.py").read_text(encoding="utf-8")
    assert "pkill -x Opera" not in text
    assert "osascript -e" not in text
    assert "pgrep -x Opera" not in text


def test_restart_opera_no_launch_when_cdp_alive(monkeypatch, tmp_path):
    ensure, rec = _load_ensure(monkeypatch, tmp_path)
    monkeypatch.setattr(ensure, "cdp_alive", lambda timeout=3: True)

    def boom(*a, **k):
        raise AssertionError("Popen must not be called when CDP is alive")

    monkeypatch.setattr(ensure.subprocess, "Popen", boom)
    assert ensure.restart_opera() is True
    assert not rec.exists()


def test_restart_opera_dead_cdp_launches_own_without_record(monkeypatch, tmp_path):
    ensure, rec = _load_ensure(monkeypatch, tmp_path)
    monkeypatch.setattr(ensure, "cdp_alive", lambda timeout=3: False)
    calls = []

    class FakePopen:
        pid = 999999

    def fake_popen(*a, **k):
        calls.append(a)
        return FakePopen()

    monkeypatch.setattr(ensure.subprocess, "Popen", fake_popen)
    assert ensure.restart_opera(wait=0) is False
    assert len(calls) == 1, "собственный экземпляр запущен один раз"
    assert not rec.exists(), "при недоказуемом ownership record не создаётся"


def test_down_refuses_wrong_exe_with_flag_and_listen(tmp_path):
    """Opera-профиль не наш: PID и CDP-флаг верны, executable path чужой."""
    foreign = _spawn_listener(tmp_path, 8953, ["--remote-debugging-port=8953"])
    rec = tmp_path / "record"
    _write_record(rec, foreign.pid, 8953)
    try:
        r = _opera_down(8953, rec)
        assert r.returncode == 1 and "refusing to stop" in r.stdout, r.stdout
        assert "executable" in r.stdout, r.stdout
        assert foreign.poll() is None, "чужой executable не должен останавливаться"
    finally:
        foreign.terminate()
        foreign.wait(timeout=10)


def _fake_uv_wrapper(tmp_path: Path, state_file: Path) -> Path:
    """Контролируемый executable-wrapper `uv` в изолированном тестовом bin-каталоге.

    Перехватывает ТОЛЬКО вызов `uv run python scripts/proc_check.py exe PID` и
    отдаёт содержимое state-файла; fail-closed: файл отсутствует/нечитаем → rc 1
    (опустой exe-результат → отказ down). Остальные вызовы делегируются реальному
    uv. Механизм неактивируем обычным production-запуском: production вызывает
    реальный uv/интерпретатор, а wrapper существует лишь во временном каталоге
    теста и подключается только через PATH этого теста."""
    bindir = tmp_path / "bin"
    bindir.mkdir(exist_ok=True)
    real_uv = shutil.which("uv")
    assert real_uv, "uv должен быть на PATH для wrapper"
    script = bindir / "uv"
    script.write_text(
        "#!/usr/bin/env bash\n"
        "if [ \"$1\" = run ] && [ \"$2\" = python ] && [ \"$3\" = scripts/proc_check.py ] "
        "&& [ \"$4\" = exe ]; then\n"
        "    cat \"$FAKE_UV_STATE\" || exit 1\n"
        "    exit 0\n"
        "fi\n"
        f"exec {shlex.quote(real_uv)} \"$@\"\n",
        encoding="utf-8")
    script.chmod(0o755)
    return bindir


def _wrap_exe_lookup(monkeypatch, cell: dict):
    """Controlled-подмена результата proc_check `exe` на границе subprocess
    внутри pytest-процесса (фаза создания record). Прочие команды делегируются
    реальному subprocess.run; cell["exe"] = None → rc 1 (fail-closed)."""
    real_run = subprocess.run

    def wrapped(cmd, *a, **k):
        if (isinstance(cmd, (list, tuple)) and len(cmd) >= 3
                and str(cmd[1]).endswith("proc_check.py") and cmd[2] == "exe"):
            if cell["exe"] is None:
                return subprocess.CompletedProcess(list(cmd), 1, "", "")
            return subprocess.CompletedProcess(list(cmd), 0,
                                               json.dumps(cell["exe"]) + "\n", "")
        return real_run(cmd, *a, **k)

    monkeypatch.setattr(subprocess, "run", wrapped)


def test_down_refuses_when_executable_changed_after_record(tmp_path, monkeypatch):
    """Round 8: сценарий A → B → C с двумя изолированными controlled-источниками
    exe-результата, ни один из которых неактивируем production-запуском:
    A: record создан штатным _record_instance() при подтверждённом ожидаемом
       executable (подмена на границе subprocess внутри pytest-процесса);
    B: controlled-источник для ТОГО ЖЕ PID переключён на другой путь
       (PID/lstart/LISTEN/CDP argv/OPERA_BIN/record не меняются);
    C: настоящий opera.sh down через controlled wrapper `uv` (fake uv в bin-
       каталоге теста) → отказ именно на executable check, rc != 0, процесс и
       record остаются."""
    opera_bin = "/Applications/Opera.app/Contents/MacOS/Opera"  # default opera.sh
    # OPERA_BIN не переопределяется ни в состоянии A, ни в состоянии B
    assert "CAREERPILOT_OPERA_BIN" not in os.environ
    rec = tmp_path / "record"
    monkeypatch.setenv("CAREERPILOT_OPERA_RECORD", str(rec))
    state_file = tmp_path / "exe_state"

    # --- Состояние A: record штатным механизмом при ожидаемом executable
    cell = {"exe": opera_bin}
    _wrap_exe_lookup(monkeypatch, cell)
    listener = _spawn_listener(tmp_path, 8953, ["--remote-debugging-port=8953"])
    try:
        time.sleep(0.7)
        lstart_a = _lstart(listener.pid)
        ensure = _load_module("ensure_opera_mod_r8", REPO / "scripts" / "ensure_opera.py")
        monkeypatch.setattr(ensure, "RECORD_PATH", str(rec))
        # предусловия ownership при ожидаемом executable
        assert ensure._cdp_listener_pids(8953) == [listener.pid]
        assert ensure._process_looks_like_cdp_opera(listener.pid, 8953) is True
        # record создаётся штатным механизмом (не _write_record)
        ensure._record_instance(listener.pid, 8953)
        assert rec.exists(), "record должен создаваться штатным _record_instance()"
        content_a = rec.read_text(encoding="utf-8")
        assert f"pid={listener.pid}\n" in content_a
        assert "port=8953\n" in content_a
        assert f"lstart={lstart_a}\n" in content_a

        # --- Состояние B: controlled exe-источник для того же PID меняется
        cell["exe"] = sys.executable
        bindir = _fake_uv_wrapper(tmp_path, state_file)
        state_file.write_text(sys.executable, encoding="utf-8")
        assert _lstart(listener.pid) == lstart_a, "pid+lstart прежние"
        exe_now = subprocess.run(
            [str(bindir / "uv"), "run", "python", "scripts/proc_check.py", "exe",
             str(listener.pid)],
            capture_output=True, text=True, timeout=30, cwd=REPO,
            env=dict(os.environ, FAKE_UV_STATE=str(state_file))).stdout
        assert exe_now.strip() == sys.executable != opera_bin
        assert PROC_CHECK.listens(listener.pid, 8953) is True  # LISTEN прежний
        assert subprocess.run(
            [sys.executable, str(REPO / "scripts" / "proc_check.py"), "opera-arg",
             str(listener.pid), "--remote-debugging-port=8953"],
            capture_output=True, timeout=30).returncode == 0  # CDP-аргумент прежний
        assert rec.read_text(encoding="utf-8") == content_a  # record не менялся
        assert "CAREERPILOT_OPERA_BIN" not in os.environ  # OPERA_BIN не менялся

        # --- Состояние C: настоящий opera.sh down через controlled uv wrapper
        r = _opera_down(8953, rec, {"PATH": f"{bindir}:{os.environ['PATH']}",
                                    "FAKE_UV_STATE": str(state_file)})
        assert r.returncode != 0, f"отказ должен быть ненулевым rc: {r.stdout}"
        assert "executable" in r.stdout and "refusing to stop" in r.stdout, r.stdout
        # отказ именно на exe-шаге: более ранние проверки пройдены, kill не вызван
        for earlier in ("record pid/port mismatch", "not alive", "start time mismatch",
                        "not LISTENING", "stopped"):
            assert earlier not in r.stdout, (earlier, r.stdout)
        assert listener.poll() is None, "процесс не должен завершаться"
        assert rec.read_text(encoding="utf-8") == content_a, "record должен сохраниться"
    finally:
        listener.terminate()
        listener.wait(timeout=10)


def test_exe_of_unset_env_uses_kernel_backend():
    """Обычный вызов exe_of() при unset test env читает kernel executable."""
    assert "CAREERPILOT_PROC_CHECK_EXE_STATE" not in os.environ
    assert PROC_CHECK.exe_of(os.getpid()) == sys.executable


def test_exe_of_ignores_stray_state_env(tmp_path, monkeypatch):
    """Случайно заданная тестовая переменная НЕ подменяет production identity."""
    bogus = tmp_path / "bogus_state"
    bogus.write_text("/nonexistent/spoofed", encoding="utf-8")
    monkeypatch.setenv("CAREERPILOT_PROC_CHECK_EXE_STATE", str(bogus))
    assert PROC_CHECK.exe_of(os.getpid()) == sys.executable, \
        "stray env не должен заменять kernel executable"


def test_fake_uv_wrapper_delegates_other_calls(tmp_path):
    """Controlled uv wrapper делегирует все не-exe вызовы реальному uv."""
    bindir = _fake_uv_wrapper(tmp_path, tmp_path / "state")
    r = subprocess.run([str(bindir / "uv"), "--version"],
                       capture_output=True, text=True, timeout=30)
    assert r.returncode == 0 and "uv" in r.stdout, r.stdout


def test_fake_uv_wrapper_fail_closed_without_state(tmp_path):
    """Отсутствие/нечитаемость state-файла → fail-closed (rc != 0)."""
    bindir = _fake_uv_wrapper(tmp_path, tmp_path / "missing_state")
    r = subprocess.run(
        [str(bindir / "uv"), "run", "python", "scripts/proc_check.py", "exe", "1"],
        capture_output=True, text=True, timeout=30, cwd=REPO,
        env=dict(os.environ, FAKE_UV_STATE=str(tmp_path / "missing_state")))
    assert r.returncode != 0


def test_stop_rechecks_identity_before_kill():
    sh = SCRIPT.read_text(encoding="utf-8")
    i_check = sh.index("proc_check.py mcp")
    i_kill = sh.index('kill "$pid"', i_check)
    assert i_check < i_kill
    op = OPERA_SH.read_text(encoding="utf-8")
    i_argv = op.index("proc_check.py opera-arg")
    i_kill2 = op.index('kill "$rec_pid"', i_argv)
    assert i_argv < i_kill2


def _load_ensure(monkeypatch, tmp_path):
    ensure = _load_module("ensure_opera_mod", REPO / "scripts" / "ensure_opera.py")
    rec = tmp_path / "record"
    monkeypatch.setattr(ensure, "RECORD_PATH", str(rec))
    # по умолчанию: единственный listener == наш pid, процесс похож на CDP Opera
    monkeypatch.setattr(ensure, "_cdp_listener_pids", lambda port=9222: [os.getpid()])
    monkeypatch.setattr(ensure, "_process_looks_like_cdp_opera", lambda pid, port=9222: True)
    return ensure, rec


def test_record_written_when_ownership_linked(tmp_path, monkeypatch):
    ensure, rec = _load_ensure(monkeypatch, tmp_path)
    ensure._record_instance(os.getpid())
    assert rec.exists()
    assert rec.read_text(encoding="utf-8").startswith(f"pid={os.getpid()}")


def test_record_not_written_foreign_listener(tmp_path, monkeypatch, capsys):
    """Пользовательский Opera уже слушает CDP: чужой экземпляр не присваиваем."""
    ensure, rec = _load_ensure(monkeypatch, tmp_path)
    monkeypatch.setattr(ensure, "_cdp_listener_pids", lambda port=9222: [999999])
    ensure._record_instance(os.getpid())
    assert not rec.exists()
    assert "not proven" in capsys.readouterr().out


def test_record_not_written_multiple_listeners(tmp_path, monkeypatch, capsys):
    ensure, rec = _load_ensure(monkeypatch, tmp_path)
    monkeypatch.setattr(ensure, "_cdp_listener_pids",
                        lambda port=9222: [os.getpid(), 999998])
    ensure._record_instance(os.getpid())
    assert not rec.exists()
    assert "not proven" in capsys.readouterr().out


def test_record_not_written_process_not_opera(tmp_path, monkeypatch, capsys):
    ensure, rec = _load_ensure(monkeypatch, tmp_path)
    monkeypatch.setattr(ensure, "_process_looks_like_cdp_opera", lambda pid, port=9222: False)
    ensure._record_instance(os.getpid())
    assert not rec.exists()
    assert "not proven" in capsys.readouterr().out


def test_record_parallel_launches_only_true_owner(tmp_path, monkeypatch, capsys):
    ensure, rec = _load_ensure(monkeypatch, tmp_path)
    monkeypatch.setattr(ensure, "_cdp_listener_pids", lambda port=9222: [111])
    ensure._record_instance(222)   # параллельный запуск: не owner
    assert not rec.exists()
    ensure._record_instance(111)   # фактический listener/owner
    assert rec.exists()
    assert rec.read_text(encoding="utf-8").startswith("pid=111")


def test_down_forbidden_when_ownership_unproven(tmp_path, monkeypatch, capsys):
    """Невозможно доказать ownership → record нет → down остановку запрещает."""
    ensure, rec = _load_ensure(monkeypatch, tmp_path)
    monkeypatch.setattr(ensure, "_cdp_listener_pids", lambda port=9222: [999999])
    ensure._record_instance(os.getpid())
    assert not rec.exists()
    r = _opera_down(8953, rec)
    assert r.returncode == 0 and "refusing to stop" in r.stdout, r.stdout


def test_looks_like_cdp_opera_checks_executable_not_argv0():
    """Подделка argv[0] на путь Opera НЕ проходит проверку исполняемого файла."""
    ensure = _load_module("ensure_opera_mod2", REPO / "scripts" / "ensure_opera.py")
    spoof = subprocess.Popen(
        [sys.executable, "-c",
         "import os, sys; os.execv(sys.executable, ['/Applications/Opera.app/"
         "Contents/MacOS/Opera', '-c', 'import time; time.sleep(30)'])"],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        time.sleep(0.5)
        assert ensure._process_looks_like_cdp_opera(spoof.pid, port=9222) is False
    finally:
        spoof.terminate()
        spoof.wait(timeout=10)


def test_record_not_written_for_spoofed_argv0(tmp_path, monkeypatch, capsys):
    """Listener с подделанным argv[0]: record не создаётся (реальная проверка)."""
    ensure = _load_module("ensure_opera_mod3", REPO / "scripts" / "ensure_opera.py")
    rec = tmp_path / "record"
    monkeypatch.setattr(ensure, "RECORD_PATH", str(rec))
    spoof = subprocess.Popen(
        [sys.executable, "-c",
         "import os, sys; os.execv(sys.executable, ['/Applications/Opera.app/"
         "Contents/MacOS/Opera', '-c', 'import time; time.sleep(30)', "
         "'--remote-debugging-port=9222'])"],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        time.sleep(0.5)
        monkeypatch.setattr(ensure, "_cdp_listener_pids", lambda port=9222: [spoof.pid])
        ensure._record_instance(spoof.pid)
        assert not rec.exists()
        assert "not proven" in capsys.readouterr().out
    finally:
        spoof.terminate()
        spoof.wait(timeout=10)


def test_down_refuses_when_port_moved_after_record(tmp_path):
    """Порт перешёл к другому процессу после создания record → down отказывает."""
    listener = _spawn_listener(tmp_path, 8953, ["--remote-debugging-port=8953"])
    rec = tmp_path / "record"
    _write_record(rec, listener.pid, 8953)
    listener.terminate()
    listener.wait(timeout=10)
    other = _spawn_listener(tmp_path, 8953, ["--remote-debugging-port=8953"])
    try:
        r = _opera_down(8953, rec)
        assert r.returncode == 1 and "refusing to stop" in r.stdout, r.stdout
        assert other.poll() is None
    finally:
        other.terminate()
        other.wait(timeout=10)


def test_record_atomic_write_multiprocess(tmp_path):
    """Независимые subprocess одновременно пишут record: файл целостен, один pid."""
    rec = tmp_path / "record"
    env = dict(os.environ, CAREERPILOT_OPERA_RECORD=str(rec))
    snippet = (
        "import importlib.util, os\n"
        f"spec = importlib.util.spec_from_file_location('eo', {str(REPO / 'scripts' / 'ensure_opera.py')!r})\n"
        "eo = importlib.util.module_from_spec(spec)\n"
        "spec.loader.exec_module(eo)\n"
        "eo._cdp_listener_pids = lambda port=9222: [os.getpid()]\n"
        "eo._process_looks_like_cdp_opera = lambda pid, port=9222: True\n"
        "eo._record_instance(os.getpid())\n"
    )
    procs = [subprocess.Popen([sys.executable, "-c", snippet], env=env,
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
             for _ in range(4)]
    for p in procs:
        p.wait(timeout=120)
    assert all(p.returncode == 0 for p in procs)
    text = rec.read_text(encoding="utf-8")
    assert text.count("pid=") == 1
    assert text.startswith("pid=")
    assert not list(tmp_path.glob(".careerpilot-opera-instance.*"))


def test_down_refuses_when_record_pid_alive_but_not_listening(tmp_path):
    """Смена владельца: record pid жив, но порт слушает ДРУГОЙ процесс → отказ."""
    sleeper = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    other = _spawn_listener(tmp_path, 8953, ["--remote-debugging-port=8953"])
    rec = tmp_path / "record"
    _write_record(rec, sleeper.pid, 8953)
    try:
        r = _opera_down(8953, rec)
        assert r.returncode == 1 and "refusing to stop" in r.stdout, r.stdout
        assert "not LISTENING" in r.stdout, r.stdout
        assert sleeper.poll() is None, "record pid не должен останавливаться"
        assert other.poll() is None, "новый владелец порта не должен останавливаться"
    finally:
        sleeper.terminate()
        sleeper.wait(timeout=10)
        other.terminate()
        other.wait(timeout=10)


def test_down_refuses_when_recipient_listens_without_cdp_flag(tmp_path):
    """Чужой процесс занял порт и слушает его, но без CDP-флага → отказ."""
    foreign = _spawn_listener(tmp_path, 8953, ["--some-other-flag"])
    rec = tmp_path / "record"
    _write_record(rec, foreign.pid, 8953)
    try:
        # override exe-пути: цепочка доходит до argv-шага (отказ по отсутствию CDP-флага)
        r = _opera_down(8953, rec, {"CAREERPILOT_OPERA_BIN": sys.executable})
        assert r.returncode == 1 and "refusing to stop" in r.stdout, r.stdout
        assert "argv lacks" in r.stdout, r.stdout
        assert foreign.poll() is None, "чужой процесс не должен останавливаться"
    finally:
        foreign.terminate()
        foreign.wait(timeout=10)


def test_record_atomic_write_and_perms(tmp_path, monkeypatch):
    ensure, rec = _load_ensure(monkeypatch, tmp_path)
    ensure._record_instance(os.getpid())
    assert rec.exists()
    assert oct(rec.stat().st_mode & 0o777) == "0o600"
    assert rec.read_text().startswith(f"pid={os.getpid()}")
    assert not list(tmp_path.glob(".careerpilot-opera-instance.*")), "temp must be cleaned"


def test_record_temp_cleanup_on_error(tmp_path, monkeypatch):
    ensure, rec = _load_ensure(monkeypatch, tmp_path)

    def boom(*a, **k):
        raise OSError("replace failed")

    monkeypatch.setattr(ensure.os, "replace", boom)
    with pytest.raises(OSError):
        ensure._record_instance(os.getpid())
    assert not rec.exists()
    assert not list(tmp_path.glob(".careerpilot-opera-instance.*"))


def test_record_parallel_writes(tmp_path, monkeypatch):
    ensure, rec = _load_ensure(monkeypatch, tmp_path)
    import threading

    def worker():
        for _ in range(5):
            ensure._record_instance(os.getpid())

    threads = [threading.Thread(target=worker) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    text = rec.read_text(encoding="utf-8")
    assert text.count("pid=") == 1
    assert text.startswith(f"pid={os.getpid()}")
    assert not list(tmp_path.glob(".careerpilot-opera-instance.*"))


def test_stop_refuses_wrong_module_listener():
    """Чужой listener с другими аргументами модуля — stop отказывается, процесс жив."""
    proc = subprocess.Popen([sys.executable, "-m", "http.server", "8949"],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        time.sleep(1.0)
        env = dict(os.environ, CAREERPILOT_MCP_PORT="8949")
        r = subprocess.run(["bash", str(SCRIPT), "stop"], capture_output=True, text=True,
                           env=env, timeout=30)
        assert r.returncode == 0, r.stdout
        assert "refusing to kill" in r.stdout, r.stdout
        assert proc.poll() is None, "чужой процесс не должен останавливаться"
    finally:
        proc.terminate()
        proc.wait(timeout=10)


def test_lifecycle_unknown_action_rc2():
    r = subprocess.run(["bash", str(LIFECYCLE), "bogus"], capture_output=True, text=True,
                       timeout=30)
    assert r.returncode == 2
    assert "unknown action" in r.stdout


def test_lifecycle_invalid_component_name():
    for bad in ("../opera", "a b", "Opera", "cron.conf"):
        r = subprocess.run(["bash", str(LIFECYCLE), "status", bad],
                           capture_output=True, text=True, timeout=30)
        assert r.returncode == 1, (bad, r.stdout)
        assert "invalid component name" in r.stdout, (bad, r.stdout)


def test_lifecycle_component_error_rc_nonzero(tmp_path):
    """Ошибка любого компонента отражается в итоговом ненулевом rc."""
    repo = tmp_path / "repo2"
    (repo / "scripts" / "lifecycle").mkdir(parents=True)
    (repo / "scripts" / "lifecycle.sh").write_text(LIFECYCLE.read_text(encoding="utf-8"), encoding="utf-8")
    (repo / "scripts" / "lifecycle.conf").write_text('COMPONENTS="bad"\n', encoding="utf-8")
    (repo / "scripts" / "lifecycle" / "bad.sh").write_text("#!/usr/bin/env bash\nexit 1\n", encoding="utf-8")
    r = subprocess.run(["bash", str(repo / "scripts" / "lifecycle.sh"), "status"],
                       capture_output=True, text=True, timeout=30)
    assert r.returncode == 1, r.stdout


def test_lifecycle_status_readonly_no_side_effects():
    """status не изменяет состояние внешних сервисов (cron/CDP до и после)."""
    def snap():
        cron = subprocess.run(["hermes", "cron", "list"], capture_output=True, text=True).stdout
        cdp = subprocess.run(["curl", "-s", "-m", "3", "-o", "/dev/null", "-w", "%{http_code}",
                              "http://127.0.0.1:9222/json/version"],
                             capture_output=True, text=True).stdout
        return cron, cdp
    before = snap()
    r = subprocess.run(["bash", str(LIFECYCLE), "status"], capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stdout
    assert before == snap()


def test_opera_no_global_pkill_and_ownership_check():
    text = (REPO / "scripts" / "lifecycle" / "opera.sh").read_text(encoding="utf-8")
    # исполняемые формы глобального завершения отсутствуют (упоминания в
    # комментариях допустимы)
    assert "pkill -x Opera" not in text
    assert "osascript -e" not in text
    assert "--remote-debugging-port=" in text and "refusing to stop" in text


def test_opera_down_refuses_unknown_owner():
    """down на тестовом порту с посторонним слушателем: отказ, слушатель жив."""
    dummy = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    dummy.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    dummy.bind(("127.0.0.1", 8952))
    dummy.listen(1)
    try:
        env = dict(os.environ, CAREERPILOT_CDP_PORT="8952")
        r = subprocess.run(["bash", str(REPO / "scripts" / "lifecycle" / "opera.sh"), "down"],
                           capture_output=True, text=True, env=env, timeout=30)
        assert r.returncode == 0, r.stdout
        assert "refusing to stop" in r.stdout, r.stdout
        with socket.create_connection(("127.0.0.1", 8952), timeout=2):
            pass
    finally:
        dummy.close()


def _fake_hermes(tmp_path: Path, rc: int) -> dict:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(parents=True, exist_ok=True)
    stub = bin_dir / "hermes"
    stub.write_text("#!/usr/bin/env bash\nexit %d\n" % rc, encoding="utf-8")
    stub.chmod(0o755)
    return dict(os.environ, PATH=f"{bin_dir}:{os.environ['PATH']}")


def test_cron_component_error_rc_nonzero(tmp_path):
    """Ошибки resume/pause — ненулевой rc и никаких сообщений об успехе."""
    cron_sh = REPO / "scripts" / "lifecycle" / "cron.sh"
    env = _fake_hermes(tmp_path, 1)
    r_up = subprocess.run(["bash", str(cron_sh), "up"], capture_output=True, text=True,
                          env=env, timeout=30)
    assert r_up.returncode == 1, r_up.stdout
    assert "90a786702564 resumed" not in r_up.stdout
    r_down = subprocess.run(["bash", str(cron_sh), "down"], capture_output=True, text=True,
                            env=env, timeout=30)
    assert r_down.returncode == 1, r_down.stdout
    assert "90a786702564 paused" not in r_down.stdout
    # успешный путь (fake hermes rc=0) — rc 0 и сообщение
    env_ok = _fake_hermes(tmp_path / "ok", 0)
    r_ok = subprocess.run(["bash", str(cron_sh), "up"], capture_output=True, text=True,
                          env=env_ok, timeout=30)
    assert r_ok.returncode == 0 and "resumed" in r_ok.stdout


def test_no_app_specifics_in_orchestrator_and_common_conf():
    """Оркестратор и общий conf не знают internals компонентов."""
    lt = LIFECYCLE.read_text(encoding="utf-8")
    ct = LIFECYCLE_CONF.read_text(encoding="utf-8")
    for tok in ("hermes", "Hermes", "JOB_ID", "cron resume", "cron pause", "opera", "Opera", "9222"):
        assert tok not in lt, tok
    for tok in ("hermes", "Hermes", "JOB_ID", "9222"):
        assert tok not in ct, tok