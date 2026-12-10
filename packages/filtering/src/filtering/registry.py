"""Source registry: maps a job source to its parser + hard filter module.

Only the module for the requested source is imported (lazy) — filters of other
platforms are never loaded. Rule files are read from Config/Filters/ at runtime.
"""

from __future__ import annotations

import importlib
from pathlib import Path

from .config import resolve_config_dir
from .parser.base import RulesError, read_rules

# source → (parser module, hard filter module, rules file name)
_SOURCES = {
    "upwork": ("filtering.parser.upwork", "filtering.hard.upwork", "UPWORK.md"),
    "linkedin": ("filtering.parser.linkedin", "filtering.hard.linkedin", "LINKEDIN.md"),
    "remoteok": ("filtering.parser.remoteok", "filtering.hard.remoteok", "REMOTEOK.md"),
    "weworkremotely": (
        "filtering.parser.weworkremotely",
        "filtering.hard.weworkremotely",
        "WE_WORK_REMOTELY.md",
    ),
}


class UnknownSourceError(Exception):
    """Job source has no registered filter module."""


def get_hard_filter(source: str):
    """Instantiate the hard filter for `source` (imports only its module)."""
    if source not in _SOURCES:
        raise UnknownSourceError(f"unknown source: {source!r}")
    _, module_name, _ = _SOURCES[source]
    module = importlib.import_module(module_name)
    filter_cls_name = "".join(part.capitalize() for part in source.split("_")) + "HardFilter"
    # module-level class naming: upwork→UpworkHardFilter, weworkremotely→WWRHardFilter
    cls = getattr(module, filter_cls_name, None)
    if cls is None:
        # fallback: first HardFilter subclass in the module
        from .hard.base import HardFilter

        cls = next(
            (v for v in vars(module).values()
             if isinstance(v, type) and issubclass(v, HardFilter) and v is not HardFilter),
            None,
        )
    if cls is None:
        raise RulesError(module_name, "no HardFilter class found")
    return cls()


def parse_source_rules(source: str, config_dir: Path | None = None):
    """Parse the rules MD for `source` (only that file is read)."""
    if source not in _SOURCES:
        raise UnknownSourceError(f"unknown source: {source!r}")
    parser_module, _, file_name = _SOURCES[source]
    parser = importlib.import_module(parser_module)
    path = Path(config_dir or resolve_config_dir()) / "Filters" / file_name
    return read_rules(path, parser.parse)