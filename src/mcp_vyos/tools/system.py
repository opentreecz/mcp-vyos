"""System configuration and inspection wrappers for VyOS."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from mcp.server.fastmcp.exceptions import ToolError

from mcp_vyos.api_client import VyOSAPIClient, VyOSAPIError, VyOSEmptyConfigError
from mcp_vyos.redaction import redact_credentials
from mcp_vyos.tools.common import apply_ops


def register_system_tools(mcp: Any, api_client: VyOSAPIClient, ssh_client: Any) -> None:
    """Register system tools."""

    @mcp.tool()
    def vyos_show_system_config(include_secrets: bool = False) -> Any:
        """Show the `system` configuration subtree (hostname, users, DNS, NTP, etc.).

        Args:
            include_secrets: Return password hashes unredacted (default False).
        """
        try:
            data = api_client.retrieve("showConfig", ["system"])
        except VyOSEmptyConfigError:
            return {"configured": False}
        except VyOSAPIError as e:
            raise ToolError(f"Failed to show system config: {e}")
        return data if include_secrets else redact_credentials(data)

    @mcp.tool()
    def vyos_show_system_info() -> Dict[str, Any]:
        """Show operational system information (version, uptime, memory, storage)."""
        out: Dict[str, Any] = {}
        for label, path in (
            ("version", ["version"]),
            ("uptime", ["system", "uptime"]),
            ("memory", ["system", "memory"]),
            ("storage", ["system", "storage"]),
        ):
            try:
                out[label] = api_client.show(path)
            except (VyOSAPIError, VyOSEmptyConfigError) as e:
                out[label] = {"error": str(e)}
        return out

    @mcp.tool()
    def vyos_show_log(count: int = 50, path: Optional[str] = None) -> Dict[str, Any]:
        """Show recent system log entries.

        Args:
            count: Number of lines to return (1-1000, default 50).
            path: Optional log subtree, e.g. "firewall" or "image". Omit for the main log.
        """
        count = max(1, min(count, 1000))
        tokens: List[str] = ["log"]
        if path:
            tokens += path.split()
        tokens += ["tail", "lines", str(count)]
        try:
            return {"output": api_client.show(tokens)}
        except (VyOSAPIError, VyOSEmptyConfigError):
            try:
                return {"output": api_client.show(["log"])}
            except (VyOSAPIError, VyOSEmptyConfigError) as e:
                raise ToolError(f"Failed to show log: {e}")

    @mcp.tool()
    def vyos_set_hostname(hostname: str, save: bool = False) -> Dict[str, Any]:
        """Set the system host name.

        Args:
            hostname: New host name.
            save: Persist after commit (default False).
        """
        path = ["system", "host-name", hostname.strip()]
        return apply_ops(
            api_client, [{"op": "set", "path": path}], save, "set hostname", hostname=hostname.strip()
        )

    @mcp.tool()
    def vyos_set_name_server(name_servers: List[str], save: bool = False) -> Dict[str, Any]:
        """Set system DNS name servers (replacing the configured list).

        Args:
            name_servers: List of resolver IP addresses.
            save: Persist after commit (default False).
        """
        if not name_servers:
            raise ToolError("Provide at least one name server.")
        ops: List[Dict[str, Any]] = [{"op": "delete", "path": ["system", "name-server"]}]
        for ns in name_servers:
            ops.append({"op": "set", "path": ["system", "name-server", ns.strip()]})
        return apply_ops(api_client, ops, save, "set name servers", operations=ops)

    @mcp.tool()
    def vyos_set_time_zone(time_zone: str, save: bool = False) -> Dict[str, Any]:
        """Set the system time zone.

        Args:
            time_zone: Zone identifier, e.g. "Europe/Prague" or "UTC".
            save: Persist after commit (default False).
        """
        path = ["system", "time-zone", time_zone.strip()]
        return apply_ops(
            api_client, [{"op": "set", "path": path}], save, "set time zone", time_zone=time_zone.strip()
        )

    @mcp.tool()
    def vyos_configure_user(
        username: str,
        plaintext_password: Optional[str] = None,
        public_keys: Optional[Dict[str, Dict[str, str]]] = None,
        level: Optional[str] = None,
        save: bool = False,
    ) -> Dict[str, Any]:
        """Create or update a login user in one commit.

        Args:
            username: Login name.
            plaintext_password: Optional plaintext password (VyOS hashes it on commit).
            public_keys: Map of key identifier -> {"type": "ssh-ed25519"|"ssh-rsa"|...,
                "key": "<base64 public key>"}.
            level: Optional privilege level, e.g. "admin" or "operator".
            save: Persist after commit (default False).
        """
        base = ["system", "login", "user", username.strip()]
        ops: List[Dict[str, Any]] = [{"op": "set", "path": base}]
        if plaintext_password is not None:
            ops.append(
                {"op": "set", "path": base + ["authentication", "plaintext-password",
                                              plaintext_password]}
            )
        for key_id, keydata in (public_keys or {}).items():
            kbase = base + ["authentication", "public-keys", key_id.strip()]
            if keydata.get("type"):
                ops.append({"op": "set", "path": kbase + ["type", keydata["type"]]})
            if keydata.get("key"):
                ops.append({"op": "set", "path": kbase + ["key", keydata["key"]]})
        if level:
            ops.append({"op": "set", "path": base + ["level", level.strip()]})
        return apply_ops(
            api_client, ops, save, "configure user", username=username.strip(), operations=ops
        )

    @mcp.tool()
    def vyos_configure_task_scheduler(
        name: str,
        executable_path: str,
        interval: Optional[str] = None,
        crontab_spec: Optional[str] = None,
        arguments: Optional[str] = None,
        save: bool = False,
    ) -> Dict[str, Any]:
        """Configure a scheduled task in one commit.

        VyOS validators require the executable together with either interval OR
        crontab-spec in the same commit, so this tool bundles them.

        Args:
            name: Task name.
            executable_path: Path to the executable to run.
            interval: Run interval, e.g. "1h" or "30m" (mutually exclusive with crontab_spec).
            crontab_spec: Crontab specification (mutually exclusive with interval).
            arguments: Optional arguments passed to the executable.
            save: Persist after commit (default False).
        """
        if not interval and not crontab_spec:
            raise ToolError("Provide either interval or crontab_spec.")
        if interval and crontab_spec:
            raise ToolError("Provide only one of interval or crontab_spec.")
        base = ["system", "task-scheduler", "task", name.strip()]
        ops: List[Dict[str, Any]] = [
            {"op": "set", "path": base + ["executable", "path", executable_path.strip()]}
        ]
        if arguments:
            ops.append({"op": "set", "path": base + ["executable", "arguments", arguments]})
        if interval:
            ops.append({"op": "set", "path": base + ["interval", interval.strip()]})
        else:
            ops.append({"op": "set", "path": base + ["crontab-spec", crontab_spec.strip()]})
        return apply_ops(
            api_client, ops, save, "configure task scheduler", task=name.strip(), operations=ops
        )
