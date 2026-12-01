"""Source and destination NAT configuration wrappers for VyOS."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from mcp.server.fastmcp.exceptions import ToolError

from mcp_vyos.api_client import VyOSAPIClient, VyOSAPIError, VyOSEmptyConfigError
from mcp_vyos.tools.common import apply_ops


def register_nat_tools(mcp: Any, api_client: VyOSAPIClient, ssh_client: Any) -> None:
    """Register NAT tools."""

    @mcp.tool()
    def vyos_show_nat(direction: Optional[str] = None) -> Any:
        """Show the NAT configuration tree.

        Args:
            direction: Optional "source" or "destination" to narrow the view.
        """
        path = ["nat"]
        if direction:
            d = direction.strip().lower()
            if d not in ("source", "destination"):
                raise ToolError("direction must be 'source' or 'destination'.")
            path.append(d)
        try:
            return api_client.retrieve("showConfig", path)
        except VyOSEmptyConfigError:
            return {"configured": False, "path": path}
        except VyOSAPIError as e:
            raise ToolError(f"Failed to show NAT: {e}")

    @mcp.tool()
    def vyos_add_source_nat_rule(
        rule: int,
        outbound_interface: str,
        translation_address: str = "masquerade",
        source_address: Optional[str] = None,
        destination_address: Optional[str] = None,
        protocol: Optional[str] = None,
        extra_fields: Optional[Dict[str, Any]] = None,
        description: Optional[str] = None,
        save: bool = False,
    ) -> Dict[str, Any]:
        """Create a source NAT (SNAT/masquerade) rule in one commit.

        Args:
            rule: Rule number.
            outbound_interface: Egress interface, e.g. "eth0".
            translation_address: "masquerade" (default) or a specific/pool address.
            source_address: Optional source match, e.g. "192.168.0.0/24".
            destination_address: Optional destination match.
            protocol: Optional protocol match, e.g. "tcp", "udp", "tcp_udp".
            extra_fields: Additional {space-separated path: value} settings.
            description: Optional description.
            save: Persist after commit (default False).
        """
        base = ["nat", "source", "rule", str(rule)]
        ops: List[Dict[str, Any]] = [
            {"op": "set", "path": base + ["outbound-interface", "name", outbound_interface.strip()]},
            {"op": "set", "path": base + ["translation", "address", translation_address.strip()]},
        ]
        if source_address:
            ops.append({"op": "set", "path": base + ["source", "address", source_address.strip()]})
        if destination_address:
            ops.append(
                {"op": "set", "path": base + ["destination", "address", destination_address.strip()]}
            )
        if protocol:
            ops.append({"op": "set", "path": base + ["protocol", protocol.strip()]})
        if description is not None:
            ops.append({"op": "set", "path": base + ["description", description]})
        _extra_ops(ops, base, extra_fields)
        return apply_ops(api_client, ops, save, "configure source NAT", rule=rule, operations=ops)

    @mcp.tool()
    def vyos_add_destination_nat_rule(
        rule: int,
        inbound_interface: str,
        translation_address: str,
        translation_port: Optional[str] = None,
        destination_port: Optional[str] = None,
        protocol: Optional[str] = None,
        destination_address: Optional[str] = None,
        extra_fields: Optional[Dict[str, Any]] = None,
        description: Optional[str] = None,
        save: bool = False,
    ) -> Dict[str, Any]:
        """Create a destination NAT (DNAT / port-forward) rule in one commit.

        The translation address is always included so the rule validates. If you
        specify a port, also specify protocol (tcp/udp).

        Args:
            rule: Rule number.
            inbound_interface: Ingress interface, e.g. "eth0".
            translation_address: Internal host to forward to, e.g. "192.168.1.10".
            translation_port: Optional internal port.
            destination_port: Optional matched external port.
            protocol: Protocol, e.g. "tcp", "udp", "tcp_udp" (required if a port is set).
            destination_address: Optional external/matched destination address.
            extra_fields: Additional {space-separated path: value} settings.
            description: Optional description.
            save: Persist after commit (default False).
        """
        if (translation_port or destination_port) and not protocol:
            raise ToolError("protocol is required when a port is specified (tcp/udp).")
        base = ["nat", "destination", "rule", str(rule)]
        ops: List[Dict[str, Any]] = [
            {"op": "set", "path": base + ["inbound-interface", "name", inbound_interface.strip()]},
            {"op": "set", "path": base + ["translation", "address", translation_address.strip()]},
        ]
        if translation_port:
            ops.append({"op": "set", "path": base + ["translation", "port", str(translation_port)]})
        if destination_port:
            ops.append({"op": "set", "path": base + ["destination", "port", str(destination_port)]})
        if destination_address:
            ops.append(
                {"op": "set", "path": base + ["destination", "address", destination_address.strip()]}
            )
        if protocol:
            ops.append({"op": "set", "path": base + ["protocol", protocol.strip()]})
        if description is not None:
            ops.append({"op": "set", "path": base + ["description", description]})
        _extra_ops(ops, base, extra_fields)
        return apply_ops(
            api_client, ops, save, "configure destination NAT", rule=rule, operations=ops
        )

    @mcp.tool()
    def vyos_delete_nat_rule(
        direction: str, rule: int, save: bool = False
    ) -> Dict[str, Any]:
        """Delete a NAT rule.

        Args:
            direction: "source" or "destination".
            rule: Rule number to delete.
            save: Persist after commit (default False).
        """
        d = direction.strip().lower()
        if d not in ("source", "destination"):
            raise ToolError("direction must be 'source' or 'destination'.")
        path = ["nat", d, "rule", str(rule)]
        return apply_ops(
            api_client, [{"op": "delete", "path": path}], save, "delete NAT rule", path=path
        )


def _extra_ops(ops: List[Dict[str, Any]], base: List[str], extra_fields: Optional[Dict[str, Any]]):
    for key, value in (extra_fields or {}).items():
        path = base + str(key).split()
        if value is not None and str(value) != "":
            path = path + [str(value)]
        ops.append({"op": "set", "path": path})
