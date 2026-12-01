"""Generic VyOS configuration primitives.

These tools map directly onto the VyOS ``/retrieve`` and ``/configure`` endpoints
and therefore reach every node in the configuration tree — firewall, NAT, VPN,
routing protocols, interfaces, services, system, VRF, QoS, containers, PKI and
high-availability alike. The higher-level wrapper modules are conveniences built
on top of these.

Key VyOS behavior the model must respect:
  * Every /configure request commits immediately and is NOT saved to disk.
    Call vyos_save_config to persist across reboots.
  * Validator-coupled fields must arrive in ONE request. Use vyos_configure_batch
    for rules/objects whose fields are validated together (e.g. a firewall rule's
    action + protocol + port, a NAT rule's translation, a scheduler task's interval).
  * commit != save. Use confirm_time for commit-confirm as a remote safety net.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Union

from mcp.server.fastmcp.exceptions import ToolError

from mcp_vyos.api_client import VyOSAPIClient, VyOSAPIError, VyOSEmptyConfigError
from mcp_vyos.redaction import redact_credentials, redact_text
from mcp_vyos.tools.common import PathInput, normalize_path, ok


def _normalize_operations(operations: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Validate and normalize a batch of configure operations."""
    if not isinstance(operations, list) or not operations:
        raise ToolError("operations must be a non-empty list of {op, path[, value]} objects.")
    normalized: List[Dict[str, Any]] = []
    for idx, raw in enumerate(operations):
        if not isinstance(raw, dict):
            raise ToolError(f"operations[{idx}] must be an object, got {type(raw).__name__}.")
        op = str(raw.get("op", "")).strip().lower()
        if op not in ("set", "delete", "comment"):
            raise ToolError(
                f"operations[{idx}].op must be 'set', 'delete' or 'comment', got {op!r}."
            )
        entry: Dict[str, Any] = {"op": op, "path": normalize_path(raw.get("path", []))}
        if not entry["path"]:
            raise ToolError(f"operations[{idx}].path must not be empty.")
        if "value" in raw and raw["value"] is not None:
            entry["path"] = entry["path"] + [str(raw["value"])]
        normalized.append(entry)
    return normalized


def register_config_core_tools(mcp: Any, api_client: VyOSAPIClient) -> None:
    """Register the generic configuration primitive tools."""

    @mcp.tool()
    def vyos_show_config(
        path: Optional[PathInput] = None, include_secrets: bool = False
    ) -> Any:
        """Retrieve the VyOS configuration tree (or a subtree) as structured JSON.

        Args:
            path: Configuration path to read (list or space-separated string). Omit
                or pass an empty list to return the entire configuration.
            include_secrets: Return credential values unredacted (default False).

        A valid path that holds no configuration returns {"configured": false} rather
        than raising, so desired-state comparisons work on a fresh system.
        """
        tokens = normalize_path(path) if path else []
        try:
            data = api_client.retrieve("showConfig", tokens)
        except VyOSEmptyConfigError:
            return {"configured": False, "path": tokens, "data": {}}
        except VyOSAPIError as e:
            raise ToolError(f"Failed to retrieve configuration: {e}")
        return data if include_secrets else redact_credentials(data)

    @mcp.tool()
    def vyos_config_exists(path: PathInput) -> Dict[str, Any]:
        """Check whether a configuration path currently exists.

        Returns {"exists": bool}. Use this before a desired-state apply to avoid the
        "empty configuration" error on fresh systems.

        Args:
            path: Configuration path (list or space-separated string).
        """
        tokens = normalize_path(path)
        if not tokens:
            raise ToolError("path must not be empty for an exists check.")
        try:
            data = api_client.retrieve("exists", tokens)
        except VyOSAPIError as e:
            raise ToolError(f"Failed to check path existence: {e}")
        return {"exists": bool(data), "path": tokens}

    @mcp.tool()
    def vyos_return_values(path: PathInput, include_secrets: bool = False) -> Any:
        """Return the value(s) of a multi-valued configuration node.

        Example: path ["interfaces","dummy","dum0","address"] returns the list of
        configured addresses.

        Args:
            path: Configuration path to the multi-valued node.
            include_secrets: Return values unredacted (default False).
        """
        tokens = normalize_path(path)
        if not tokens:
            raise ToolError("path must not be empty.")
        try:
            data = api_client.retrieve("returnValues", tokens)
        except VyOSEmptyConfigError:
            return []
        except VyOSAPIError as e:
            raise ToolError(f"Failed to retrieve values: {e}")
        return data if include_secrets else redact_credentials(data)

    @mcp.tool()
    def vyos_show_config_commands(include_secrets: bool = False) -> Dict[str, Any]:
        """Export the running configuration as flat `set ...` commands (backup/diff).

        Equivalent to the operational command `show configuration commands`.

        Args:
            include_secrets: Return secrets unredacted (default False).
        """
        try:
            data = api_client.show(["configuration", "commands"])
        except VyOSAPIError as e:
            raise ToolError(f"Failed to export configuration commands: {e}")
        text = data if isinstance(data, str) else str(data)
        if not include_secrets:
            text = redact_text(text)
        return {"commands": text}

    @mcp.tool()
    def vyos_set(
        path: PathInput,
        value: Optional[str] = None,
        confirm_time: Optional[int] = None,
        save: bool = False,
    ) -> Dict[str, Any]:
        """Apply a single `set` command and commit it immediately.

        Args:
            path: Configuration path (list or space-separated string), e.g.
                "interfaces dummy dum1 address".
            value: Optional final value appended to the path, e.g. "10.11.0.1/32".
            confirm_time: If > 0, commit-confirm: the change reverts after this many
                minutes unless vyos_confirm_commit is called. Use as a remote safety net.
            save: Persist to /config/config.boot after a successful commit (default False).

        NOTE: fields validated together must be set in one request — use
        vyos_configure_batch for those. A single set that leaves a rule/object
        incomplete will fail validation.
        """
        tokens = normalize_path(path)
        if not tokens:
            raise ToolError("path must not be empty.")
        if value is not None:
            tokens = tokens + [str(value)]
        try:
            api_client.check_writable("set configuration")
            api_client.configure({"op": "set", "path": tokens}, confirm_time=confirm_time)
        except (VyOSAPIError, PermissionError) as e:
            raise ToolError(f"set failed: {e}")
        saved = _maybe_save(api_client, save)
        return ok(path=tokens, confirm_time=confirm_time, saved=saved)

    @mcp.tool()
    def vyos_delete(
        path: PathInput,
        confirm_time: Optional[int] = None,
        save: bool = False,
    ) -> Dict[str, Any]:
        """Apply a single `delete` command and commit it immediately.

        Args:
            path: Configuration path to delete (list or space-separated string). Include
                a trailing value to delete only one entry of a multi-valued node.
            confirm_time: If > 0, commit-confirm (reverts unless confirmed).
            save: Persist to /config/config.boot after a successful commit (default False).
        """
        tokens = normalize_path(path)
        if not tokens:
            raise ToolError("path must not be empty.")
        try:
            api_client.check_writable("delete configuration")
            api_client.configure({"op": "delete", "path": tokens}, confirm_time=confirm_time)
        except (VyOSAPIError, PermissionError) as e:
            raise ToolError(f"delete failed: {e}")
        saved = _maybe_save(api_client, save)
        return ok(path=tokens, confirm_time=confirm_time, saved=saved)

    @mcp.tool()
    def vyos_comment(path: PathInput, comment: str, save: bool = False) -> Dict[str, Any]:
        """Attach a comment to a configuration node.

        Args:
            path: Configuration path to annotate.
            comment: Comment text (empty string removes the comment).
            save: Persist after commit (default False).
        """
        tokens = normalize_path(path)
        if not tokens:
            raise ToolError("path must not be empty.")
        try:
            api_client.check_writable("comment configuration")
            api_client.configure({"op": "comment", "path": tokens + [comment]})
        except (VyOSAPIError, PermissionError) as e:
            raise ToolError(f"comment failed: {e}")
        saved = _maybe_save(api_client, save)
        return ok(path=tokens, saved=saved)

    @mcp.tool()
    def vyos_configure_batch(
        operations: List[Dict[str, Any]],
        confirm_time: Optional[int] = None,
        save: bool = False,
    ) -> Dict[str, Any]:
        """Apply multiple set/delete/comment operations as a single commit transaction.

        This is the workhorse for anything whose fields are validated together: a
        firewall rule (action + protocol + ports), a NAT rule (translation), a VXLAN
        or tunnel block, a scheduler task (executable + interval). Sending such fields
        in separate requests fails validation because each request commits on its own.

        Args:
            operations: List of objects, each {"op": "set"|"delete"|"comment",
                "path": [...] or "a b c", optional "value": "..."}. The value, if given,
                is appended to the path.
            confirm_time: If > 0, commit-confirm for the whole transaction.
            save: Persist to /config/config.boot after a successful commit (default False).

        A list is applied atomically per component: if one operation fails, nothing is
        committed for that component. The error names the component and missing field.
        """
        ops = _normalize_operations(operations)
        try:
            api_client.check_writable("configure batch")
            api_client.configure(ops, confirm_time=confirm_time)
        except (VyOSAPIError, PermissionError) as e:
            raise ToolError(f"configure batch failed: {e}")
        saved = _maybe_save(api_client, save)
        return ok(operations=ops, count=len(ops), confirm_time=confirm_time, saved=saved)


def _maybe_save(api_client: VyOSAPIClient, save: bool) -> Union[bool, str]:
    """Optionally persist the running configuration to disk after a commit."""
    if not save:
        return False
    try:
        api_client.config_file("save")
        return True
    except VyOSAPIError as e:
        return f"commit succeeded but save failed: {e}"
