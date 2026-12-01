"""Interface configuration and inspection wrappers for VyOS."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from mcp.server.fastmcp.exceptions import ToolError

from mcp_vyos.api_client import VyOSAPIClient, VyOSAPIError, VyOSEmptyConfigError
from mcp_vyos.redaction import redact_credentials
from mcp_vyos.tools.common import ok

_IFACE_TYPES = {
    "ethernet", "bonding", "bridge", "dummy", "loopback", "vti", "wireguard",
    "tunnel", "vxlan", "pppoe", "wwan", "wireless", "pseudo-ethernet", "macsec",
    "geneve", "l2tpv3", "virtual-ethernet", "input", "openvpn",
}


def register_interface_tools(
    mcp: Any, api_client: VyOSAPIClient, ssh_client: Any
) -> None:
    """Register interface tools."""

    @mcp.tool()
    def vyos_list_interfaces(include_secrets: bool = False) -> Any:
        """List all configured interfaces and their configuration subtree.

        Args:
            include_secrets: Return WireGuard/tunnel keys unredacted (default False).
        """
        try:
            data = api_client.retrieve("showConfig", ["interfaces"])
        except VyOSEmptyConfigError:
            return {"configured": False, "interfaces": {}}
        except VyOSAPIError as e:
            raise ToolError(f"Failed to list interfaces: {e}")
        return data if include_secrets else redact_credentials(data)

    @mcp.tool()
    def vyos_get_interface(
        type: str, name: str, include_secrets: bool = False
    ) -> Any:
        """Get the configuration of a single interface.

        Args:
            type: Interface type, e.g. "ethernet", "wireguard", "bridge", "dummy".
            name: Interface name, e.g. "eth0", "wg0", "br0".
            include_secrets: Return keys unredacted (default False).
        """
        itype = _validate_type(type)
        try:
            data = api_client.retrieve("showConfig", ["interfaces", itype, name.strip()])
        except VyOSEmptyConfigError:
            return {"configured": False, "type": itype, "name": name.strip()}
        except VyOSAPIError as e:
            raise ToolError(f"Failed to get interface {itype} {name}: {e}")
        return data if include_secrets else redact_credentials(data)

    @mcp.tool()
    def vyos_show_interfaces_status() -> Dict[str, Any]:
        """Show live operational status of all interfaces (link, addresses, counters)."""
        try:
            return {"output": api_client.show(["interfaces"])}
        except VyOSAPIError as e:
            raise ToolError(f"Failed to show interface status: {e}")

    @mcp.tool()
    def vyos_set_interface_address(
        type: str,
        name: str,
        address: str,
        save: bool = False,
    ) -> Dict[str, Any]:
        """Assign an IP address (or "dhcp"/"dhcpv6") to an interface.

        Args:
            type: Interface type, e.g. "ethernet", "dummy", "bridge".
            name: Interface name, e.g. "eth0".
            address: CIDR address like "192.0.2.1/24", or "dhcp"/"dhcpv6".
            save: Persist after commit (default False).
        """
        itype = _validate_type(type)
        path = ["interfaces", itype, name.strip(), "address", address.strip()]
        return _apply(api_client, [{"op": "set", "path": path}], save, path=path)

    @mcp.tool()
    def vyos_configure_interface(
        type: str,
        name: str,
        settings: Dict[str, Any],
        description: Optional[str] = None,
        save: bool = False,
    ) -> Dict[str, Any]:
        """Configure an interface with a set of leaf settings in one commit.

        All settings are applied together, so interdependent fields validate correctly.

        Args:
            type: Interface type, e.g. "ethernet", "bridge", "bonding", "vxlan",
                "wireguard", "tunnel", "dummy", "loopback".
            name: Interface name, e.g. "eth1", "br0", "wg0".
            settings: Map of setting path (relative to the interface) to value. The key
                may be space-separated for nested nodes. Examples:
                  {"address": "192.0.2.1/24", "mtu": "1500"}
                  {"vni": "100", "remote": "203.0.113.9", "source-address": "198.51.100.1"}
                  {"private-key": "...", "peer WG0 allowed-ips": "0.0.0.0/0"}
                A value of null/empty creates a valueless node.
            description: Optional interface description.
            save: Persist after commit (default False).
        """
        itype = _validate_type(type)
        base = ["interfaces", itype, name.strip()]
        ops: List[Dict[str, Any]] = []
        if description is not None:
            ops.append({"op": "set", "path": base + ["description", description]})
        for key, value in (settings or {}).items():
            leaf = str(key).split()
            path = base + leaf
            if value is not None and str(value) != "":
                path = path + [str(value)]
            ops.append({"op": "set", "path": path})
        if not ops:
            raise ToolError("Provide at least one setting or a description.")
        return _apply(api_client, ops, save, type=itype, name=name.strip(), operations=ops)

    @mcp.tool()
    def vyos_delete_interface(
        type: str, name: str, save: bool = False
    ) -> Dict[str, Any]:
        """Delete an interface or disconnect a physical interface's configuration.

        Args:
            type: Interface type, e.g. "dummy", "wireguard", "vxlan".
            name: Interface name, e.g. "dum1", "wg0".
            save: Persist after commit (default False).
        """
        itype = _validate_type(type)
        path = ["interfaces", itype, name.strip()]
        return _apply(api_client, [{"op": "delete", "path": path}], save, path=path)


def _validate_type(type: str) -> str:
    itype = type.strip().lower()
    if itype not in _IFACE_TYPES:
        raise ToolError(
            f"Unknown interface type '{type}'. Known types: {', '.join(sorted(_IFACE_TYPES))}."
        )
    return itype


def _apply(
    api_client: VyOSAPIClient, ops: List[Dict[str, Any]], save: bool, **extra: Any
) -> Dict[str, Any]:
    try:
        api_client.check_writable("configure interface")
        api_client.configure(ops)
    except (VyOSAPIError, PermissionError) as e:
        raise ToolError(f"interface configuration failed: {e}")
    saved = False
    if save:
        try:
            api_client.config_file("save")
            saved = True
        except VyOSAPIError as e:
            saved = f"commit succeeded but save failed: {e}"
    return ok(saved=saved, **extra)
