"""Main FastMCP server for VyOS management."""

from __future__ import annotations

import argparse
import logging
import sys
from typing import Optional

from dotenv import load_dotenv
from mcp.server.fastmcp import FastMCP

from mcp_vyos.api_client import VyOSAPIClient
from mcp_vyos.config import Config, get_config, set_config
from mcp_vyos.ssh_client import VyOSSSHClient
from mcp_vyos.tools.config_core import register_config_core_tools
from mcp_vyos.tools.firewall import register_firewall_tools
from mcp_vyos.tools.interfaces import register_interface_tools
from mcp_vyos.tools.lifecycle import register_lifecycle_tools
from mcp_vyos.tools.nat import register_nat_tools
from mcp_vyos.tools.operational import register_operational_tools
from mcp_vyos.tools.raw import register_raw_tools
from mcp_vyos.tools.routing import register_routing_tools
from mcp_vyos.tools.services import register_service_tools
from mcp_vyos.tools.system import register_system_tools
from mcp_vyos.tools.vpn import register_vpn_tools

# Log to stderr only, preserving stdout for the stdio JSON-RPC stream.
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    stream=sys.stderr,
)
logger = logging.getLogger("mcp_vyos")


def create_server(config: Optional[Config] = None) -> FastMCP:
    """Create and configure the FastMCP server instance."""
    cfg = config or get_config()
    set_config(cfg)

    mcp = FastMCP(
        "vyos",
        instructions=(
            "VyOS Router MCP Server.\n"
            "Configure and operate a VyOS router over the HTTPS API (and optional SSH). "
            "Generic primitives (vyos_show_config, vyos_set, vyos_delete, vyos_configure_batch, "
            "vyos_show, vyos_generate) reach every node in the configuration tree; typed wrappers "
            "cover interfaces, firewall, NAT, routing (BGP/OSPF/static), services (DHCP/DNS/SSH/NTP), "
            "VPN (WireGuard/IPsec/OpenVPN) and system. vyos_raw_api_call hits any endpoint directly.\n"
            "IMPORTANT: every /configure request commits immediately but is NOT saved to disk — use "
            "vyos_save_config (or save=True) to persist. Fields validated together (a firewall rule's "
            "action+protocol+port, a NAT rule's translation, a scheduler task's interval) MUST be sent "
            "in one request; use vyos_configure_batch or the wrappers, which build complete transactions. "
            "Use confirm_time for commit-confirm as a safety net when reconfiguring remotely. "
            "Secrets are redacted by default; pass include_secrets=true only when a value is needed."
        ),
    )

    api_client = VyOSAPIClient(cfg)
    ssh_client = VyOSSSHClient(cfg)

    register_config_core_tools(mcp, api_client)
    register_operational_tools(mcp, api_client, ssh_client)
    register_lifecycle_tools(mcp, api_client)
    register_interface_tools(mcp, api_client, ssh_client)
    register_firewall_tools(mcp, api_client, ssh_client)
    register_nat_tools(mcp, api_client, ssh_client)
    register_routing_tools(mcp, api_client, ssh_client)
    register_service_tools(mcp, api_client, ssh_client)
    register_vpn_tools(mcp, api_client, ssh_client)
    register_system_tools(mcp, api_client, ssh_client)
    register_raw_tools(mcp, api_client)

    return mcp


def main() -> None:
    """CLI entrypoint for running the VyOS MCP server."""
    parser = argparse.ArgumentParser(description="MCP Server for VyOS")
    parser.add_argument(
        "--env-file", type=str, default=None, help="Path to .env configuration file"
    )
    parser.add_argument(
        "--transport",
        choices=["stdio", "sse"],
        default="stdio",
        help="MCP transport protocol (default: stdio)",
    )
    parser.add_argument(
        "--host", type=str, default="127.0.0.1", help="Host for SSE transport (default: 127.0.0.1)"
    )
    parser.add_argument(
        "--port", type=int, default=8000, help="Port for SSE transport (default: 8000)"
    )

    args = parser.parse_args()

    if args.env_file:
        load_dotenv(args.env_file, override=True)
    else:
        load_dotenv()

    cfg = Config.from_env()
    server = create_server(cfg)

    logger.info(
        "Starting VyOS MCP server (transport=%s, url=%s, ssh=%s, readonly=%s)",
        args.transport,
        cfg.url,
        cfg.ssh_enabled,
        cfg.readonly,
    )

    if args.transport == "sse":
        server.settings.host = args.host
        server.settings.port = args.port
        server.run(transport="sse")
    else:
        server.run(transport="stdio")


if __name__ == "__main__":
    main()
