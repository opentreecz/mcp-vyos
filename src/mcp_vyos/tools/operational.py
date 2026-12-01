"""Operational-mode and diagnostic tools for VyOS (/show, /generate, /info, ping...)."""

from __future__ import annotations

import re
import shlex
from typing import Any, Dict, Optional

from mcp.server.fastmcp.exceptions import ToolError

from mcp_vyos.api_client import VyOSAPIClient, VyOSAPIError, VyOSEmptyConfigError
from mcp_vyos.redaction import redact_text
from mcp_vyos.ssh_client import VyOSSSHClient, VyOSSSHError
from mcp_vyos.tools.common import PathInput, normalize_path

_SAFE_HOST_RE = re.compile(r"^[a-zA-Z0-9.\-_:]+$")


def _validate_host(host: str) -> str:
    cleaned = host.strip()
    if not cleaned or not _SAFE_HOST_RE.match(cleaned):
        raise ToolError(
            f"Invalid host '{host}'. Only letters, digits, dots, dashes, underscores "
            "and colons are allowed."
        )
    return cleaned


def register_operational_tools(
    mcp: Any, api_client: VyOSAPIClient, ssh_client: VyOSSSHClient
) -> None:
    """Register operational and diagnostic tools."""

    @mcp.tool()
    def vyos_show(path: PathInput, include_secrets: bool = False) -> Dict[str, Any]:
        """Run an operational-mode `show` command and return its text output.

        Examples of path: "interfaces", "ip route", "system image",
        "vpn ipsec sa", "interfaces wireguard wg0".

        Args:
            path: The show command tokens (list or space-separated string), WITHOUT
                the leading word "show".
            include_secrets: Return output unredacted (default False).
        """
        tokens = normalize_path(path)
        if not tokens:
            raise ToolError("path must not be empty.")
        try:
            data = api_client.show(tokens)
        except VyOSAPIError as e:
            # SSH fallback for operational commands.
            if ssh_client.config.ssh_enabled:
                try:
                    res = ssh_client.execute_command("show " + " ".join(tokens))
                    out = res["stdout"]
                    return {"output": out if include_secrets else redact_text(out),
                            "source": "ssh", "exit_code": res["exit_code"]}
                except VyOSSSHError:
                    pass
            raise ToolError(f"show failed: {e}")
        text = data if isinstance(data, str) else data
        if isinstance(text, str) and not include_secrets:
            text = redact_text(text)
        return {"output": text, "source": "api"}

    @mcp.tool()
    def vyos_generate(path: PathInput) -> Dict[str, Any]:
        """Run a `generate` command, e.g. a WireGuard key-pair or a self-signed cert.

        Example path: "pki wireguard key-pair".

        Args:
            path: The generate command tokens, WITHOUT the leading word "generate".
                Secrets in the output are NOT redacted — generated keys are the point.
        """
        tokens = normalize_path(path)
        if not tokens:
            raise ToolError("path must not be empty.")
        try:
            api_client.check_writable("generate")
            data = api_client.generate(tokens)
        except (VyOSAPIError, PermissionError) as e:
            raise ToolError(f"generate failed: {e}")
        return {"output": data}

    @mcp.tool()
    def vyos_get_info() -> Dict[str, Any]:
        """Get general system information from the public /info endpoint.

        Returns the VyOS version, hostname and welcome banner. This endpoint does
        not require authentication and is a good connectivity check.
        """
        try:
            return {"info": api_client.info()}
        except VyOSAPIError as e:
            raise ToolError(f"Failed to get info: {e}")

    @mcp.tool()
    def vyos_ping(host: str, count: int = 4) -> Dict[str, Any]:
        """Ping a host from the VyOS router.

        Args:
            host: Target IP address or hostname.
            count: Number of echo requests (1-20, default 4).
        """
        valid = _validate_host(host)
        count = max(1, min(count, 20))
        return _op_or_ssh(
            api_client, ssh_client,
            api_path=["ping", valid, "count", str(count)],
            ssh_cmd=f"ping {shlex.quote(valid)} count {count}",
        )

    @mcp.tool()
    def vyos_traceroute(host: str) -> Dict[str, Any]:
        """Run a traceroute from the VyOS router to a destination.

        Args:
            host: Target IP address or hostname.
        """
        valid = _validate_host(host)
        return _op_or_ssh(
            api_client, ssh_client,
            api_path=["traceroute", valid],
            ssh_cmd=f"traceroute {shlex.quote(valid)}",
        )

    @mcp.tool()
    def vyos_dns_lookup(host: str, nameserver: Optional[str] = None) -> Dict[str, Any]:
        """Resolve a hostname from the VyOS router.

        Args:
            host: Hostname or IP to resolve.
            nameserver: Optional DNS server to query.
        """
        valid = _validate_host(host)
        cmd = f"host {shlex.quote(valid)}"
        api_path = ["host", valid]
        if nameserver:
            valid_ns = _validate_host(nameserver)
            cmd += f" {shlex.quote(valid_ns)}"
            api_path += [valid_ns]
        return _op_or_ssh(api_client, ssh_client, api_path=api_path, ssh_cmd=cmd)


def _op_or_ssh(
    api_client: VyOSAPIClient,
    ssh_client: VyOSSSHClient,
    api_path: list,
    ssh_cmd: str,
) -> Dict[str, Any]:
    """Run a diagnostic via the API /show endpoint, falling back to SSH."""
    try:
        data = api_client.show(api_path)
        return {"output": data, "source": "api"}
    except (VyOSAPIError, VyOSEmptyConfigError) as api_err:
        if ssh_client.config.ssh_enabled:
            try:
                res = ssh_client.execute_command(ssh_cmd)
                return {
                    "output": res["stdout"],
                    "error": res["stderr"],
                    "exit_code": res["exit_code"],
                    "source": "ssh",
                }
            except VyOSSSHError as ssh_err:
                raise ToolError(f"Diagnostic failed (api: {api_err}; ssh: {ssh_err})")
        raise ToolError(f"Diagnostic failed: {api_err}")
