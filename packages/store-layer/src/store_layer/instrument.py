"""Runtime-инструменталиция Shared Store Layer (T032, SC-007).

LEDGER считает read/write-операции четырёх store'ов, выполненные ЧЕРЕЗ API слоя
(вызываются из `store_layer/api.py`). `guard_direct_access()` патчит write-методы
(`save/add/remove/mark_seen`) и `__init__` store-классов: вызовы из кода ВНЕ пакета
store-layer фиксируются как BYPASS (обход слоя). Read-only reader-методы на объектах,
возвращённых read-API, НЕ патчатся — контрактом store-layer разрешено read-only
чтение загруженного store'а вне мутационного цикла.
"""
from __future__ import annotations

import contextlib
import sys
import threading
from collections import defaultdict
from pathlib import Path

import store_layer

_LAYER_DIR = str(Path(store_layer.__file__).resolve().parent)
_LOCK = threading.Lock()
_LEDGER: dict[tuple[str, str], int] = defaultdict(int)
_BYPASS: list[tuple[str, str, str]] = []

STORES = ("pending", "scores", "dead_urls", "resolved")


def reset() -> None:
    with _LOCK:
        _LEDGER.clear()
        _BYPASS.clear()


def record(store: str, op: str) -> None:
    with _LOCK:
        _LEDGER[(store, op)] += 1


def record_bypass(store: str, op: str, caller: str) -> None:
    with _LOCK:
        _BYPASS.append((store, op, caller))


def snapshot() -> tuple[dict[tuple[str, str], int], list[tuple[str, str, str]]]:
    with _LOCK:
        return dict(_LEDGER), list(_BYPASS)


def _make_wrapper(store: str, method: str, real, internal_dirs: tuple[str, ...]):
    def wrapper(self, *a, **k):
        frame = sys._getframe(1)
        caller = frame.f_code.co_filename
        if not caller.startswith(internal_dirs):
            record_bypass(store, method, caller)
        return real(self, *a, **k)

    return wrapper


@contextlib.contextmanager
def guard_direct_access():
    """Патч write-методов и __init__ store-классов; обходы слоя фиксируются в BYPASS.

    Внутренние self.save()/self.add() вызовы ВСЕРЕДРИ store-пакетов (filtering/dedup)
    не считаются обходом: это часть штатного пути записи слоя (add -> save внутри).
    """
    from dedup.store import DedupStore
    from filtering.pending import PendingStore
    from filtering.resolved import ResolvedStore
    from filtering.scores import ScoreStore
    import dedup.store as _ds_mod
    import filtering.pending as _fp_mod
    import filtering.resolved as _fr_mod
    import filtering.scores as _fs_mod

    internal_dirs = (
        _LAYER_DIR,
        str(Path(_fp_mod.__file__).resolve().parent),
        str(Path(_fs_mod.__file__).resolve().parent),
        str(Path(_fr_mod.__file__).resolve().parent),
        str(Path(_ds_mod.__file__).resolve().parent),
    )
    targets = (
        (PendingStore, "pending"),
        (ScoreStore, "scores"),
        (ResolvedStore, "resolved"),
        (DedupStore, "dead_urls"),
    )
    saved = []
    for cls, store in targets:
        for method in ("save", "add", "remove", "mark_seen", "__init__"):
            if not hasattr(cls, method):
                continue
            real = getattr(cls, method)
            saved.append((cls, method, real))
            setattr(cls, method, _make_wrapper(store, method, real, internal_dirs))
    try:
        yield
    finally:
        for cls, method, real in saved:
            setattr(cls, method, real)