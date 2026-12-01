"""Raw escape-hatch tool for calling any VyOS API endpoint directly.

Guarantees 100% coverage of anything the typed wrappers do not expose.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Union

from mcp.server.fastmcp.exceptions import ToolError

from mcp_vyos.api_client import VyOSAPIClient, VyOSAPIError
from mcp_vyos.redaction import redact_credentials, redact_text

_WRITE_ENDPOINTS = {
    "configure",
    "config-file",
    "reset",
    "reconnect",
    "reboot",
    "poweroff",
    "image",
    "generate",
}


def register_raw_tools(mcp: Any, api_client: VyOSAPIClient) -> None:
    """Register the raw API call tool."""

    @mcp.tool()
    def vyos_raw_api_call(
        endpoint: str,
        data: Union[Dict[str, Any], List[Dict[str, Any]]],
        confirm_time: Optional[int] = None,
        include_secrets: bool = False,
    ) -> Any:
        """Call any VyOS API endpoint directly with a raw operation payload.

        Use this for anything the higher-level tools do not cover. Write endpoints
        (configure, config-file, reset, reconnect, reboot, poweroff, image, generate)
        are blocked when VYOS_READONLY=true.

        Args:
            endpoint: Endpoint name without the leading slash, e.g. "retrieve",
                "configure", "show", "generate", "config-file", "reset", "image".
            data: The operation object (or list of objects for /configure), e.g.
                {"op": "showConfig", "path": ["firewall"]} or
                [{"op": "set", "path": ["interfaces","dummy","dum1","address","10.0.0.1/32"]}].
            confirm_time: Optional commit-confirm window (minutes) for write endpoints.
            include_secrets: Return results unredacted (default False).

        Returns the unwrapped "data" field of the VyOS response envelope.
        """
        ep = endpoint.strip().strip("/").lower()
        if not ep:
            raise ToolError("endpoint must not be empty.")
        if ep in _WRITE_ENDPOINTS:
            try:
                api_client.check_writable(f"raw call to /{ep}")
            except PermissionError as e:
                raise ToolError(str(e))

        extra = {"confirm_time": confirm_time} if confirm_time else None
        try:
            result = api_client.call(ep, data, extra_fields=extra)
        except (VyOSAPIError, PermissionError) as e:
            raise ToolError(f"Raw call to /{ep} failed: {e}")

        if include_secrets:
            return result
        if isinstance(result, str):
            return redact_text(result)
        return redact_credentials(result)
