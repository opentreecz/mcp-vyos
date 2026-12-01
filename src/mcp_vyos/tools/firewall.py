"""Firewall configuration and inspection wrappers for VyOS.

VyOS 1.4+ uses the zone-free "firewall ipv4/ipv6 <hook> filter rule <N>" model
plus named rule-sets and firewall groups. Rules must be created with their coupled
fields (action, and protocol together with port) in one commit, so these tools
build a single transaction per rule.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from mcp.server.fastmcp.exceptions import ToolError

from mcp_vyos.api_client import VyOSAPIClient, VyOSAPIError, VyOSEmptyConfigError
from mcp_vyos.tools.common import ok

_FAMILIES = {"ipv4", "ipv6"}
_HOOKS = {"forward", "input", "output", "name", "ipv6-name"}
_GROUP_TYPES = {
    "address-group", "network-group", "port-group", "interface-group",
    "mac-group", "domain-group", "ipv6-address-group", "ipv6-network-group",
}


def register_firewall_tools(mcp: Any, api_client: VyOSAPIClient, ssh_client: Any) -> None:
    """Register firewall tools."""

    @mcp.tool()
    def vyos_show_firewall(section: Optional[str] = None) -> Any:
        """Show the firewall configuration tree (optionally a subsection).

        Args:
            section: Optional subsection, e.g. "ipv4", "group", "ipv6 forward filter".
        """
        path = ["firewall"] + (section.split() if section else [])
        try:
            return api_client.retrieve("showConfig", path)
        except VyOSEmptyConfigError:
            return {"configured": False, "path": path}
        except VyOSAPIError as e:
            raise ToolError(f"Failed to show firewall: {e}")

    @mcp.tool()
    def vyos_list_firewall_rules(family: str = "ipv4", hook: str = "forward") -> Any:
        """List the rules of a firewall filter hook.

        Args:
            family: "ipv4" or "ipv6".
            hook: "forward", "input" or "output".
        """
        fam = _validate_family(family)
        h = hook.strip().lower()
        path = ["firewall", fam, h, "filter"]
        try:
            return api_client.retrieve("showConfig", path)
        except VyOSEmptyConfigError:
            return {"configured": False, "path": path}
        except VyOSAPIError as e:
            raise ToolError(f"Failed to list firewall rules: {e}")

    @mcp.tool()
    def vyos_add_firewall_rule(
        rule: int,
        action: str,
        family: str = "ipv4",
        hook: str = "forward",
        fields: Optional[Dict[str, Any]] = None,
        description: Optional[str] = None,
        save: bool = False,
    ) -> Dict[str, Any]:
        """Create or update a firewall filter rule in a single commit.

        The action is always included so the rule validates. Protocol-dependent fields
        (destination/source port) require 'protocol' to be present in `fields`.

        Args:
            rule: Rule number (lower numbers are evaluated first).
            action: "accept", "drop", "reject", "jump", "return", "continue".
            family: "ipv4" or "ipv6".
            hook: "forward", "input" or "output".
            fields: Map of rule setting to value, space-separated keys for nested nodes.
                Examples:
                  {"protocol": "tcp", "destination port": "443", "state established": "enable"}
                  {"source address": "192.0.2.0/24", "destination group address-group WEB": ""}
                  {"log": "enable"}
            description: Optional rule description.
            save: Persist after commit (default False).
        """
        fam = _validate_family(family)
        h = hook.strip().lower()
        base = ["firewall", fam, h, "filter", "rule", str(rule)]
        ops: List[Dict[str, Any]] = [{"op": "set", "path": base + ["action", action.strip()]}]
        if description is not None:
            ops.append({"op": "set", "path": base + ["description", description]})
        for key, value in (fields or {}).items():
            path = base + str(key).split()
            if value is not None and str(value) != "":
                path = path + [str(value)]
            ops.append({"op": "set", "path": path})
        return _apply(api_client, ops, save, rule=rule, operations=ops)

    @mcp.tool()
    def vyos_delete_firewall_rule(
        rule: int,
        family: str = "ipv4",
        hook: str = "forward",
        save: bool = False,
    ) -> Dict[str, Any]:
        """Delete a firewall filter rule.

        Args:
            rule: Rule number to delete.
            family: "ipv4" or "ipv6".
            hook: "forward", "input" or "output".
            save: Persist after commit (default False).
        """
        fam = _validate_family(family)
        h = hook.strip().lower()
        path = ["firewall", fam, h, "filter", "rule", str(rule)]
        return _apply(api_client, [{"op": "delete", "path": path}], save, path=path)

    @mcp.tool()
    def vyos_set_firewall_default_action(
        action: str,
        family: str = "ipv4",
        hook: str = "forward",
        save: bool = False,
    ) -> Dict[str, Any]:
        """Set the default action of a firewall filter hook.

        Args:
            action: "accept", "drop" or "reject".
            family: "ipv4" or "ipv6".
            hook: "forward", "input" or "output".
            save: Persist after commit (default False).
        """
        fam = _validate_family(family)
        h = hook.strip().lower()
        path = ["firewall", fam, h, "filter", "default-action", action.strip()]
        return _apply(api_client, [{"op": "set", "path": path}], save, path=path)

    @mcp.tool()
    def vyos_configure_firewall_group(
        group_type: str,
        name: str,
        members: List[str],
        description: Optional[str] = None,
        save: bool = False,
    ) -> Dict[str, Any]:
        """Create or extend a firewall group (address/network/port/interface/...).

        Args:
            group_type: One of address-group, network-group, port-group, interface-group,
                mac-group, domain-group, ipv6-address-group, ipv6-network-group.
            name: Group name.
            members: List of members (addresses, networks, ports or interface names)
                added to the group.
            description: Optional group description.
            save: Persist after commit (default False).
        """
        gtype = group_type.strip().lower()
        if gtype not in _GROUP_TYPES:
            raise ToolError(
                f"Unknown group type '{group_type}'. Known: {', '.join(sorted(_GROUP_TYPES))}."
            )
        if not members:
            raise ToolError("Provide at least one member.")
        member_leaf = "port" if gtype == "port-group" else (
            "interface" if gtype == "interface-group" else (
                "mac-address" if gtype == "mac-group" else "address"
            )
        )
        if "network" in gtype:
            member_leaf = "network"
        if "domain" in gtype:
            member_leaf = "address"
        base = ["firewall", "group", gtype, name.strip()]
        ops: List[Dict[str, Any]] = []
        if description is not None:
            ops.append({"op": "set", "path": base + ["description", description]})
        for member in members:
            ops.append({"op": "set", "path": base + [member_leaf, str(member)]})
        return _apply(api_client, ops, save, group=name.strip(), operations=ops)


def _validate_family(family: str) -> str:
    fam = family.strip().lower()
    if fam not in _FAMILIES:
        raise ToolError(f"family must be 'ipv4' or 'ipv6', got {family!r}.")
    return fam


def _apply(
    api_client: VyOSAPIClient, ops: List[Dict[str, Any]], save: bool, **extra: Any
) -> Dict[str, Any]:
    try:
        api_client.check_writable("configure firewall")
        api_client.configure(ops)
    except (VyOSAPIError, PermissionError) as e:
        raise ToolError(f"firewall configuration failed: {e}")
    saved = False
    if save:
        try:
            api_client.config_file("save")
            saved = True
        except VyOSAPIError as e:
            saved = f"commit succeeded but save failed: {e}"
    return ok(saved=saved, **extra)
