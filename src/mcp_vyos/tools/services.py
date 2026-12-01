"""Service configuration wrappers for VyOS (DHCP, DNS, SSH, NTP ...)."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from mcp.server.fastmcp.exceptions import ToolError

from mcp_vyos.api_client import VyOSAPIClient, VyOSAPIError, VyOSEmptyConfigError
from mcp_vyos.tools.common import apply_ops


def register_service_tools(mcp: Any, api_client: VyOSAPIClient, ssh_client: Any) -> None:
    """Register service tools."""

    @mcp.tool()
    def vyos_list_services() -> Any:
        """Show the configured `service` subtree (DHCP, DNS, SSH, NTP, SNMP, ...)."""
        try:
            return api_client.retrieve("showConfig", ["service"])
        except VyOSEmptyConfigError:
            return {"configured": False}
        except VyOSAPIError as e:
            raise ToolError(f"Failed to list services: {e}")

    @mcp.tool()
    def vyos_show_dhcp_leases() -> Dict[str, Any]:
        """Show active DHCP server leases."""
        try:
            return {"output": api_client.show(["dhcp", "server", "leases"])}
        except (VyOSAPIError, VyOSEmptyConfigError) as e:
            raise ToolError(f"Failed to show DHCP leases: {e}")

    @mcp.tool()
    def vyos_configure_dhcp_server(
        shared_network: str,
        subnet: str,
        settings: Dict[str, Any],
        save: bool = False,
    ) -> Dict[str, Any]:
        """Configure a DHCP server shared-network subnet in one commit.

        Args:
            shared_network: Shared-network name, e.g. "LAN".
            subnet: Subnet CIDR, e.g. "192.168.0.0/24".
            settings: {space-separated path: value} under the subnet, e.g.
                {"subnet-id": "1",
                 "option default-router": "192.168.0.1",
                 "option name-server": "192.168.0.1",
                 "range 0 start": "192.168.0.100",
                 "range 0 stop": "192.168.0.200"}.
            save: Persist after commit (default False).
        """
        if not settings:
            raise ToolError("Provide at least one DHCP subnet setting.")
        base = [
            "service", "dhcp-server", "shared-network-name", shared_network.strip(),
            "subnet", subnet.strip(),
        ]
        ops: List[Dict[str, Any]] = []
        for key, value in settings.items():
            path = base + str(key).split()
            if value is not None and str(value) != "":
                path = path + [str(value)]
            ops.append({"op": "set", "path": path})
        return apply_ops(
            api_client, ops, save, "configure DHCP server",
            shared_network=shared_network.strip(), subnet=subnet.strip(), operations=ops,
        )

    @mcp.tool()
    def vyos_configure_dns_forwarding(
        settings: Dict[str, Any],
        save: bool = False,
    ) -> Dict[str, Any]:
        """Configure the DNS forwarding service in one commit.

        Args:
            settings: {space-separated path: value} under "service dns forwarding", e.g.
                {"listen-address": "192.168.0.1",
                 "allow-from": "192.168.0.0/24",
                 "name-server": "1.1.1.1",
                 "cache-size": "10000"}.
            save: Persist after commit (default False).
        """
        if not settings:
            raise ToolError("Provide at least one DNS forwarding setting.")
        base = ["service", "dns", "forwarding"]
        ops: List[Dict[str, Any]] = []
        for key, value in settings.items():
            path = base + str(key).split()
            if value is not None and str(value) != "":
                path = path + [str(value)]
            ops.append({"op": "set", "path": path})
        return apply_ops(api_client, ops, save, "configure DNS forwarding", operations=ops)

    @mcp.tool()
    def vyos_configure_ssh(
        port: Optional[int] = None,
        settings: Optional[Dict[str, Any]] = None,
        save: bool = False,
    ) -> Dict[str, Any]:
        """Enable/configure the SSH service in one commit.

        Args:
            port: Optional listen port (default VyOS uses 22 when the service exists).
            settings: Additional {space-separated path: value} under "service ssh",
                e.g. {"disable-password-authentication": "", "listen-address": "192.168.0.1"}.
            save: Persist after commit (default False).
        """
        base = ["service", "ssh"]
        ops: List[Dict[str, Any]] = [{"op": "set", "path": base}]
        if port is not None:
            ops.append({"op": "set", "path": base + ["port", str(port)]})
        for key, value in (settings or {}).items():
            path = base + str(key).split()
            if value is not None and str(value) != "":
                path = path + [str(value)]
            ops.append({"op": "set", "path": path})
        return apply_ops(api_client, ops, save, "configure SSH service", operations=ops)

    @mcp.tool()
    def vyos_configure_ntp(
        servers: List[str],
        settings: Optional[Dict[str, Any]] = None,
        save: bool = False,
    ) -> Dict[str, Any]:
        """Configure NTP servers in one commit.

        Args:
            servers: List of NTP server hostnames/IPs.
            settings: Additional {space-separated path: value} under "service ntp".
            save: Persist after commit (default False).
        """
        if not servers:
            raise ToolError("Provide at least one NTP server.")
        base = ["service", "ntp"]
        ops: List[Dict[str, Any]] = [
            {"op": "set", "path": base + ["server", s.strip()]} for s in servers
        ]
        for key, value in (settings or {}).items():
            path = base + str(key).split()
            if value is not None and str(value) != "":
                path = path + [str(value)]
            ops.append({"op": "set", "path": path})
        return apply_ops(api_client, ops, save, "configure NTP", operations=ops)
