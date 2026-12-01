"""Shared helpers for VyOS MCP tool modules."""

from __future__ import annotations

import shlex
from typing import Any, List, Union

from mcp.server.fastmcp.exceptions import ToolError

PathInput = Union[str, List[str]]


def normalize_path(path: PathInput) -> List[str]:
    """Coerce a VyOS config/operational path into a list of string tokens.

    Accepts either a native list (``["interfaces", "ethernet", "eth0"]``) or a
    shell-like string (``"interfaces ethernet eth0"``). Quoted segments in the
    string form are preserved as single tokens.
    """
    if isinstance(path, str):
        try:
            tokens = shlex.split(path)
        except ValueError:
            tokens = path.split()
        return [t for t in tokens if t != ""]
    if isinstance(path, list):
        result: List[str] = []
        for item in path:
            if item is None:
                continue
            result.append(str(item))
        return result
    raise ToolError(
        f"Invalid path {path!r}: provide a list of strings or a space-separated string."
    )


def as_tool_error(exc: Exception) -> ToolError:
    """Wrap an exception as a ToolError with its message."""
    return ToolError(str(exc))


def ok(data: Any = None, **extra: Any) -> dict:
    """Build a uniform success result for write-style tools."""
    result = {"success": True, "data": data}
    result.update(extra)
    return result


def apply_ops(api_client: Any, ops: List[dict], save: bool, action: str, **extra: Any) -> dict:
    """Commit a batch of configure operations and optionally save to disk.

    Centralizes the readonly check, error wrapping and save-after-commit behavior
    shared by the domain wrapper tools.
    """
    # Imported lazily to avoid a circular import at module load time.
    from mcp_vyos.api_client import VyOSAPIError

    try:
        api_client.check_writable(action)
        api_client.configure(ops)
    except (VyOSAPIError, PermissionError) as e:
        raise ToolError(f"{action} failed: {e}")
    saved: Any = False
    if save:
        try:
            api_client.config_file("save")
            saved = True
        except VyOSAPIError as e:
            saved = f"commit succeeded but save failed: {e}"
    return ok(saved=saved, **extra)
