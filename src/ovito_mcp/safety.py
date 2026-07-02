"""Path safety: confine file arguments to an optional OVITO_DATA_ROOT allowlist.

If OVITO_DATA_ROOT is set, every file path a tool touches must resolve inside it (symlinks and
``..`` escapes rejected). If it is unset, paths are unrestricted (single-user desktop default).
"""

from __future__ import annotations

import os
from pathlib import Path

from fastmcp.exceptions import ToolError


def resolve_path(path: str) -> Path:
    """Resolve ``path`` and enforce the OVITO_DATA_ROOT allowlist if configured."""
    p = Path(path).expanduser().resolve()
    root_env = os.environ.get("OVITO_DATA_ROOT")
    if root_env:
        root = Path(root_env).expanduser().resolve()
        if not p.is_relative_to(root):
            raise ToolError(f"Path escapes OVITO_DATA_ROOT ({root}): {path}")
    if not p.exists():
        raise ToolError(f"File not found: {path}")
    return p
