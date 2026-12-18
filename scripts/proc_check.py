"""True argv of a process on macOS via sysctl KERN_PROCARGS2 + identity checks.

Modes:
  argv PID            -> JSON array of the process argv (true boundaries)
  mcp PID PORT        -> rc 0 iff argv == [<exe>, "-m", "careerpilot_mcp.server",
                        "--http", "--port", PORT] (element-wise) AND pid listens PORT
  opera-arg PID ARG   -> rc 0 iff ARG is an exact argv element

Fail-safe: any error (bad pid, sysctl failure, parse issue) -> rc 1, so callers
(refuse-to-stop paths) stay on the safe side.
"""

from __future__ import annotations

import ctypes
import json
import subprocess
import sys

CTL_KERN = 1
KERN_PROCARGS2 = 49
MCP_MODULE = "careerpilot_mcp.server"


def parse_procargs2(data: bytes) -> tuple[str, list[str]]:
    """Parse a KERN_PROCARGS2 buffer into (exe_path, argv[0..argc-1]).

    Layout (macOS): int32 argc; NUL-terminated exe path (KERNEL-provided real
    executable — NOT argv[0], which is spoofable); padding NULs; then exactly
    argc NUL-terminated argument strings (argv[0] == exe path in practice),
    then envp. Empty argument strings INSIDE argv are preserved; only the
    padding NULs immediately after the exe path are skipped. Any ambiguity/
    truncation raises ValueError (callers fail safe).
    """
    if len(data) < 4:
        raise ValueError("buffer too short for argc")
    argc = int.from_bytes(data[:4], "little")
    if argc <= 0 or argc > 4096:
        raise ValueError(f"implausible argc={argc}")
    pos = 4

    def take_string() -> bytes:
        nonlocal pos
        j = data.find(b"\0", pos)
        if j < 0:
            raise ValueError("truncated buffer: string without NUL")
        s = data[pos:j]
        pos = j + 1
        return s

    exe = take_string().decode("utf-8", "replace")
    # padding перед argv[0]: подряд идущие NUL сразу после exe-пути
    while pos < len(data) and data[pos] == 0:
        pos += 1
    args = [take_string().decode("utf-8", "replace") for _ in range(argc)]
    return exe, args


def argv_of(pid: int) -> list[str]:
    return parse_procargs2(sysctl_procargs2(pid))[1]


def exe_of(pid: int) -> str:
    return parse_procargs2(sysctl_procargs2(pid))[0]


def sysctl_procargs2(pid: int) -> bytes:
    libc = ctypes.CDLL("libc.dylib", use_errno=True)
    mib = (ctypes.c_int * 4)(CTL_KERN, KERN_PROCARGS2, pid, 0)
    size = ctypes.c_size_t(0)
    # size probe (buffer NULL)
    libc.sysctl(mib, 4, None, ctypes.byref(size), None, 0)
    if size.value == 0:
        raise RuntimeError("sysctl size probe failed")
    buf = ctypes.create_string_buffer(size.value)
    if libc.sysctl(mib, 4, buf, ctypes.byref(size), None, 0) != 0:
        raise RuntimeError("sysctl KERN_PROCARGS2 failed")
    return buf.raw[: size.value]


def listens(pid: int, port: int) -> bool:
    """Pid реально слушает порт в состоянии TCP LISTEN (не ESTABLISHED).

    lsof -sTCP:LISTEN отфильтровывает по состоянию сокета; ошибка команды
    (rc не 0/1) — fail-safe False (владельцем порта считаем только
    подтверждённый LISTEN).
    """
    r = subprocess.run(["lsof", "-nP", "-t", "-iTCP:%d" % port, "-sTCP:LISTEN"],
                       capture_output=True, text=True)
    if r.returncode not in (0, 1):
        return False
    return str(pid) in r.stdout.split()


def check_mcp(pid: int, port: int) -> int:
    argv = argv_of(pid)
    expected = ["-m", MCP_MODULE, "--http", "--port", str(port)]
    # argv == [<argv0>, *expected] element-wise (true boundaries, no empties).
    if len(argv) != len(expected) + 1:
        return 1
    if argv[1:] != expected:
        return 1
    # kernel executable path процесса == Python executable фактической
    # конфигурации запуска (тот же интерпретатор, что и у proc_check под
    # `uv run`). argv[0] НЕ считается признаком exe (может не совпадать).
    if exe_of(pid) != sys.executable:
        return 1
    if not listens(pid, port):
        return 1
    return 0


def check_opera_arg(pid: int, arg: str) -> int:
    return 0 if arg in argv_of(pid) else 1


def main() -> int:
    if len(sys.argv) < 3:
        print("usage: proc_check.py {argv PID | exe PID | mcp PID PORT | opera-arg PID ARG}")
        return 2
    mode, pid = sys.argv[1], int(sys.argv[2])
    try:
        if mode == "argv":
            print(json.dumps(argv_of(pid)))
            return 0
        if mode == "exe":
            print(json.dumps(exe_of(pid)))
            return 0
        if mode == "mcp":
            return check_mcp(pid, int(sys.argv[3]))
        if mode == "opera-arg":
            return check_opera_arg(pid, sys.argv[3])
    except Exception:
        return 1
    print("proc_check: unknown mode")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())