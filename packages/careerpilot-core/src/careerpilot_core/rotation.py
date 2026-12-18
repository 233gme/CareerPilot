"""CareerPilot Core rotation: удаление ТОЛЬКО маркированных (swept, `.recovered`) прогонов
старше KEEP=7 по timestamp имени (FR-004). Немаркированные и карантинные прогоны ротацией
не удаляются. Выполняется под global lock (хук цикла report)."""
import shutil
from datetime import datetime, timezone
from pathlib import Path

from store_layer import api as layer


def _parse_age_days(name: str, now=None):
    """Возраст прогона в днях по имени `YYYY-MM-DD_HH-MM`; None если имя не парсится."""
    try:
        d = datetime.strptime(name, "%Y-%m-%d_%H-%M").replace(tzinfo=timezone.utc)
    except ValueError:
        return None
    now = now or datetime.now(timezone.utc)
    return (now - d).days


def run_rotation(runs_root, keep_days=7, now=None):
    """Удаляет swept-прогоны старше keep_days; возвращает список удалённых имён."""
    deleted = []
    with layer.global_lock():
        root = Path(runs_root)
        if not root.exists():
            return deleted
        for rd in sorted(root.iterdir()):
            if not rd.is_dir() or rd.name.startswith("."):
                continue
            if not (rd / ".recovered").exists():
                continue  # немаркированный — не объект ротации
            age = _parse_age_days(rd.name, now)
            if age is None or age < keep_days:
                continue
            shutil.rmtree(rd)
            deleted.append(rd.name)
    return deleted