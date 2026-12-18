"""CareerPilot Core artifacts: атомарная запись артефактов прогона + stamp.

T017: артефакты пишутся через `store_layer.api.atomic_write_json` (tmp+os.replace);
`.fetch_complete` — token-stamp с отпечатком `{dev, ino, size, mtime_ns}` записанного
`candidates.json`; stamp пишется ПОСЛЕ артефактов; частичных состояний candidates.json не
допускается (crash в replace оставляет предыдущее содержимое и удаляет tmp).
"""
import json
import os
from pathlib import Path

from store_layer import api as layer


def _fingerprint(path: Path) -> dict:
    st = os.stat(path)
    return {
        "dev": st.st_dev,
        "ino": st.st_ino,
        "size": st.st_size,
        "mtime_ns": st.st_mtime_ns,
    }


def write_run_artifacts(run_dir, candidates, summary) -> Path:
    run_dir = Path(run_dir)
    run_dir.mkdir(parents=True, exist_ok=True)
    cand = run_dir / "candidates.json"
    summ = run_dir / "summary.json"
    layer.atomic_write_json(cand, candidates)
    layer.atomic_write_json(summ, summary)
    layer.atomic_write_json(
        run_dir / ".fetch_complete",
        {"type": "fetch_complete", "fingerprint": _fingerprint(cand)},
    )
    return run_dir


def read_stamp(run_dir):
    """Содержимое `.fetch_complete` или None (отсутствует/не читается)."""
    p = Path(run_dir) / ".fetch_complete"
    if not p.exists():
        return None
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def is_stamp_valid(run_dir) -> bool:
    """T021: stamp действителен только если отпечаток `.fetch_complete` совпадает с
    текущим stat `candidates.json`; устаревший stamp недействителен (data-model Markers)."""
    p = Path(run_dir)
    cand = p / "candidates.json"
    stamp = read_stamp(run_dir)
    if not stamp or not cand.exists():
        return False
    fp = stamp.get("fingerprint") or {}
    cur = _fingerprint(cand)
    return all(fp.get(k) == cur[k] for k in ("dev", "ino", "size", "mtime_ns"))