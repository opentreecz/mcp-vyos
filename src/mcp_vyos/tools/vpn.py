"""VPN configuration wrappers for VyOS (WireGuard, IPsec, OpenVPN)."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from mcp.server.fastmcp.exceptions import ToolError

from mcp_vyos.api_client import VyOSAPIClient, VyOSAPIError, VyOSEmptyConfigError
from mcp_vyos.redaction import redact_credentials
from mcp_vyos.tools.common import apply_ops


def register_vpn_tools(mcp: Any, api_client: VyOSAPIClient, ssh_client: Any) -> None:
    """Register VPN tools."""

    @mcp.tool()
    def vyos_show_vpn_config(kind: Optional[str] = None, include_secrets: bool = False) -> Any:
        """Show VPN/WireGuard configuration (keys redacted by default).

        Args:
            kind: One of "wireguard", "ipsec", "openvpn", "l2tp", "pptp", "sstp".
                Omit to show all VPN and WireGuard config.
            include_secrets: Return keys/PSKs unredacted (default False).
        """
        results: Dict[str, Any] = {}
        targets = {
            "wireguard": ["interfaces", "wireguard"],
            "openvpn": ["interfaces", "openvpn"],
            "ipsec": ["vpn", "ipsec"],
            "l2tp": ["vpn", "l2tp"],
            "pptp": ["vpn", "pptp"],
            "sstp": ["vpn", "sstp"],
        }
        if kind:
            k = kind.strip().lower()
            if k not in targets:
                raise ToolError(f"Unknown kind '{kind}'. Known: {', '.join(targets)}.")
            selected = {k: targets[k]}
        else:
            selected = targets
        for key, path in selected.items():
            try:
                results[key] = api_client.retrieve("showConfig", path)
            except VyOSEmptyConfigError:
                results[key] = {"configured": False}
            except VyOSAPIError as e:
                results[key] = {"error": str(e)}
        return results if include_secrets else redact_credentials(results)

    @mcp.tool()
    def vyos_show_vpn_status(kind: str = "ipsec") -> Dict[str, Any]:
        """Show live VPN status.

        Args:
            kind: "ipsec" (security associations), "wireguard" (peer handshakes),
                or "openvpn" (sessions).
        """
        k = kind.strip().lower()
        paths = {
            "ipsec": ["vpn", "ipsec", "sa"],
            "wireguard": ["interfaces", "wireguard"],
            "openvpn": ["openvpn", "server", "status"],
        }
        if k not in paths:
            raise ToolError(f"kind must be one of {', '.join(paths)}.")
        try:
            return {"kind": k, "output": api_client.show(paths[k])}
        except (VyOSAPIError, VyOSEmptyConfigError) as e:
            raise ToolError(f"Failed to show {k} status: {e}")

    @mcp.tool()
    def vyos_configure_wireguard(
        interface: str,
        address: Optional[str] = None,
        private_key: Optional[str] = None,
        listen_port: Optional[int] = None,
        peers: Optional[Dict[str, Dict[str, Any]]] = None,
        save: bool = False,
    ) -> Dict[str, Any]:
        """Configure a WireGuard interface and its peers in one commit.

        Generate a key-pair first with vyos_generate(path="pki wireguard key-pair").

        Args:
            interface: WireGuard interface name, e.g. "wg0".
            address: Interface address, e.g. "10.0.0.1/24".
            private_key: The interface private key.
            listen_port: UDP listen port.
            peers: Map of peer name -> settings, e.g.
                {"to-site-b": {"public-key": "...", "allowed-ips": "10.0.0.2/32",
                               "address": "203.0.113.5", "port": "51820",
                               "persistent-keepalive": "15"}}.
                "allowed-ips" accepts a single value; pass a list via extra batch calls
                for multiple. Nested keys may be space-separated.
            save: Persist after commit (default False).
        """
        base = ["interfaces", "wireguard", interface.strip()]
        ops: List[Dict[str, Any]] = [{"op": "set", "path": base}]
        if address:
            ops.append({"op": "set", "path": base + ["address", address.strip()]})
        if private_key:
            ops.append({"op": "set", "path": base + ["private-key", private_key.strip()]})
        if listen_port is not None:
            ops.append({"op": "set", "path": base + ["port", str(listen_port)]})
        for peer, psettings in (peers or {}).items():
            pbase = base + ["peer", peer.strip()]
            for key, value in (psettings or {}).items():
                path = pbase + str(key).split()
                if value is not None and str(value) != "":
                    path = path + [str(value)]
                ops.append({"op": "set", "path": path})
        return apply_ops(
            api_client, ops, save, "configure WireGuard", interface=interface.strip(),
        )

    @mcp.tool()
    def vyos_configure_ipsec_site_to_site(
        peer: str,
        settings: Dict[str, Any],
        save: bool = False,
    ) -> Dict[str, Any]:
        """Configure an IPsec site-to-site peer in one commit.

        Args:
            peer: Peer identifier (name or address), e.g. "203.0.113.5".
            settings: {space-separated path: value} under
                "vpn ipsec site-to-site peer <peer>", e.g.
                {"authentication mode": "pre-shared-secret",
                 "authentication pre-shared-secret": "SECRET",
                 "ike-group": "IKE-1", "connection-type": "initiate",
                 "tunnel 0 local prefix": "192.168.0.0/24",
                 "tunnel 0 remote prefix": "192.168.1.0/24",
                 "tunnel 0 esp-group": "ESP-1"}.
            save: Persist after commit (default False).
        """
        if not settings:
            raise ToolError("Provide at least one IPsec peer setting.")
        base = ["vpn", "ipsec", "site-to-site", "peer", peer.strip()]
        ops: List[Dict[str, Any]] = []
        for key, value in settings.items():
            path = base + str(key).split()
            if value is not None and str(value) != "":
                path = path + [str(value)]
            ops.append({"op": "set", "path": path})
        return apply_ops(
            api_client, ops, save, "configure IPsec site-to-site", peer=peer.strip(),
        )

    @mcp.tool()
    def vyos_configure_openvpn(
        interface: str,
        settings: Dict[str, Any],
        save: bool = False,
    ) -> Dict[str, Any]:
        """Configure an OpenVPN interface in one commit.

        Args:
            interface: OpenVPN interface name, e.g. "vtun0".
            settings: {space-separated path: value} under "interfaces openvpn <if>", e.g.
                {"mode": "site-to-site", "protocol": "udp",
                 "local-address": "10.255.0.1", "remote-address": "10.255.0.2",
                 "shared-secret-key": "KEY"}.
            save: Persist after commit (default False).
        """
        if not settings:
            raise ToolError("Provide at least one OpenVPN setting.")
        base = ["interfaces", "openvpn", interface.strip()]
        ops: List[Dict[str, Any]] = [{"op": "set", "path": base}]
        for key, value in settings.items():
            path = base + str(key).split()
            if value is not None and str(value) != "":
                path = path + [str(value)]
            ops.append({"op": "set", "path": path})
        return apply_ops(
            api_client, ops, save, "configure OpenVPN", interface=interface.strip(),
        )
