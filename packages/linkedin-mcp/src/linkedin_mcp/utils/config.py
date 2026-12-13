"""Configuration for LinkedIn MCP."""

import os
from pathlib import Path

# Ports
PORT = int(os.environ.get("LINKEDIN_MCP_PORT", 8932))
UPWORK_MCP_PORT = int(os.environ.get("UPWORK_MCP_PORT", 8931))
CDP_PORT = int(os.environ.get("CDP_PORT", 9222))

# Paths
PROFILE_DIR = Path.home() / ".upwork-mcp" / "chrome-profile"

# Defaults
DEFAULT_KEYWORDS = "backend"
DEFAULT_LOCATION = ""
DEFAULT_DISTANCE = 25
DEFAULT_TIME_POSTED = "any"
DEFAULT_LIMIT = 20
