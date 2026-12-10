"""Config directory resolution (single source: CAREERPILOT_CONFIG_DIR env or Obsidian default)."""

from __future__ import annotations

import os
from pathlib import Path

DEFAULT_CONFIG_DIR = Path(
    os.path.expanduser(
        "~/Library/Mobile Documents/iCloud~md~obsidian/Documents/Agent/CareerPilot/Config"
    )
)


def resolve_config_dir() -> Path:
    env = os.environ.get("CAREERPILOT_CONFIG_DIR")
    return Path(env) if env else DEFAULT_CONFIG_DIR