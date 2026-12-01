"""Routing: static routes and dynamic protocols (BGP, OSPF) for VyOS."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from mcp.server.fastmcp.exceptions import ToolError

from mcp_vyos.api_client import VyOSAPIClient, VyOSAPIError, VyOSEmptyConfigError
from mcp_vyos.tools.common import apply_ops


def register_routing_tools(mcp: Any, api_client: VyOSAPIClient, ssh_client: Any) -> None:
    """Register routing tools."""

    @mcp.tool()
    def vyos_show_routes(family: str = "ip", prefix: Optional[str] = None) -> Dict[str, Any]:
        """Show the operational routing table (FIB).

        Args:
            family: "ip" for IPv4 (default) or "ipv6".
            prefix: Optional destination prefix to look up, e.g. "10.0.0.0/8".
        """
        fam = family.strip().lower()
        if fam not in ("ip", "ipv6"):
            raise ToolError("family must be 'ip' or 'ipv6'.")
        path = [fam, "route"]
        if prefix:
            path.append(prefix.strip())
        try:
            return {"output": api_client.show(path)}
        except VyOSAPIError as e:
            raise ToolError(f"Failed to show routes: {e}")

    @mcp.tool()
    def vyos_add_static_route(
        destination: str,
        next_hop: Optional[str] = None,
        interface: Optional[str] = None,
        distance: Optional[int] = None,
        family: str = "ipv4",
        save: bool = False,
    ) -> Dict[str, Any]:
        """Add a static route (IPv4 or IPv6) in one commit.

        Provide a next_hop, an interface, or both.

        Args:
            destination: Destination prefix, e.g. "10.0.0.0/8" or "::/0".
            next_hop: Gateway address, e.g. "192.0.2.1".
            interface: Egress interface for an interface route, e.g. "eth1".
            distance: Optional administrative distance.
            family: "ipv4" (default) or "ipv6".
            save: Persist after commit (default False).
        """
        fam = family.strip().lower()
        route_kw = "route" if fam == "ipv4" else "route6"
        if fam not in ("ipv4", "ipv6"):
            raise ToolError("family must be 'ipv4' or 'ipv6'.")
        if not next_hop and not interface:
            raise ToolError("Provide next_hop, interface, or both.")
        base = ["protocols", "static", route_kw, destination.strip()]
        ops: List[Dict[str, Any]] = []
        if next_hop:
            nh = base + ["next-hop", next_hop.strip()]
            ops.append({"op": "set", "path": nh})
            if distance is not None:
                ops.append({"op": "set", "path": nh + ["distance", str(distance)]})
        if interface:
            ifp = base + ["interface", interface.strip()]
            ops.append({"op": "set", "path": ifp})
            if distance is not None and not next_hop:
                ops.append({"op": "set", "path": ifp + ["distance", str(distance)]})
        return apply_ops(
            api_client, ops, save, "add static route", destination=destination.strip(), operations=ops
        )

    @mcp.tool()
    def vyos_delete_static_route(
        destination: str, family: str = "ipv4", save: bool = False
    ) -> Dict[str, Any]:
        """Delete a static route.

        Args:
            destination: Destination prefix to remove.
            family: "ipv4" (default) or "ipv6".
            save: Persist after commit (default False).
        """
        fam = family.strip().lower()
        route_kw = "route" if fam == "ipv4" else "route6"
        path = ["protocols", "static", route_kw, destination.strip()]
        return apply_ops(
            api_client, [{"op": "delete", "path": path}], save, "delete static route", path=path
        )

    @mcp.tool()
    def vyos_configure_bgp(
        local_as: int,
        settings: Optional[Dict[str, Any]] = None,
        neighbors: Optional[Dict[str, Dict[str, Any]]] = None,
        save: bool = False,
    ) -> Dict[str, Any]:
        """Configure BGP: local AS, global settings and neighbors in one commit.

        Args:
            local_as: Local autonomous system number.
            settings: Global BGP settings as {space-separated path: value}, e.g.
                {"parameters router-id": "192.0.2.1", "address-family ipv4-unicast network":
                 "203.0.113.0/24"}.
            neighbors: Map of neighbor IP -> settings map, e.g.
                {"192.0.2.2": {"remote-as": "65002",
                               "address-family ipv4-unicast soft-reconfiguration": "inbound"}}.
            save: Persist after commit (default False).
        """
        base = ["protocols", "bgp", "system-as", str(local_as)]
        ops: List[Dict[str, Any]] = [{"op": "set", "path": base}]
        bgp = ["protocols", "bgp"]
        for key, value in (settings or {}).items():
            path = bgp + str(key).split()
            if value is not None and str(value) != "":
                path = path + [str(value)]
            ops.append({"op": "set", "path": path})
        for neighbor, nsettings in (neighbors or {}).items():
            nbase = bgp + ["neighbor", neighbor.strip()]
            for key, value in (nsettings or {}).items():
                path = nbase + str(key).split()
                if value is not None and str(value) != "":
                    path = path + [str(value)]
                ops.append({"op": "set", "path": path})
        return apply_ops(api_client, ops, save, "configure BGP", local_as=local_as, operations=ops)

    @mcp.tool()
    def vyos_configure_ospf(
        settings: Dict[str, Any],
        save: bool = False,
    ) -> Dict[str, Any]:
        """Configure OSPF settings in one commit.

        Args:
            settings: {space-separated path: value} under "protocols ospf", e.g.
                {"parameters router-id": "192.0.2.1",
                 "area 0 network": "192.0.2.0/24",
                 "interface eth1 cost": "10"}.
            save: Persist after commit (default False).
        """
        if not settings:
            raise ToolError("Provide at least one OSPF setting.")
        ospf = ["protocols", "ospf"]
        ops: List[Dict[str, Any]] = []
        for key, value in settings.items():
            path = ospf + str(key).split()
            if value is not None and str(value) != "":
                path = path + [str(value)]
            ops.append({"op": "set", "path": path})
        return apply_ops(api_client, ops, save, "configure OSPF", operations=ops)

    @mcp.tool()
    def vyos_show_bgp_summary() -> Dict[str, Any]:
        """Show the operational BGP summary (neighbors and session states)."""
        try:
            return {"output": api_client.show(["ip", "bgp", "summary"])}
        except (VyOSAPIError, VyOSEmptyConfigError) as e:
            raise ToolError(f"Failed to show BGP summary: {e}")

    @mcp.tool()
    def vyos_show_ospf_neighbor() -> Dict[str, Any]:
        """Show operational OSPF neighbor adjacencies."""
        try:
            return {"output": api_client.show(["ip", "ospf", "neighbor"])}
        except (VyOSAPIError, VyOSEmptyConfigError) as e:
            raise ToolError(f"Failed to show OSPF neighbors: {e}")
