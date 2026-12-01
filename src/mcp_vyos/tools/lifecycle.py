"""Lifecycle and persistence tools: save/load/merge, commit-confirm, reset,
reconnect, reboot, poweroff and image management."""

from __future__ import annotations

from typing import Any, Dict, Optional

from mcp.server.fastmcp.exceptions import ToolError

from mcp_vyos.api_client import VyOSAPIClient, VyOSAPIError
from mcp_vyos.tools.common import PathInput, normalize_path, ok


def register_lifecycle_tools(mcp: Any, api_client: VyOSAPIClient) -> None:
    """Register lifecycle and persistence tools."""

    @mcp.tool()
    def vyos_save_config(file: Optional[str] = None) -> Dict[str, Any]:
        """Save the running configuration to disk so it survives a reboot.

        The /configure endpoint commits but never saves; call this to persist.

        Args:
            file: Optional target path. Defaults to /config/config.boot.
        """
        try:
            api_client.check_writable("save configuration")
            data = api_client.config_file("save", file=file)
        except (VyOSAPIError, PermissionError) as e:
            raise ToolError(f"save failed: {e}")
        return ok(data=data, file=file or "/config/config.boot")

    @mcp.tool()
    def vyos_load_config(
        file: Optional[str] = None, string: Optional[str] = None
    ) -> Dict[str, Any]:
        """Replace the running configuration from a file or a config string.

        Args:
            file: Path to a configuration file on the router (e.g. /config/test.config).
            string: A full configuration in curly-brace format (alternative to file).
        """
        if not file and not string:
            raise ToolError("Provide either 'file' or 'string'.")
        try:
            api_client.check_writable("load configuration")
            data = api_client.config_file("load", file=file, string=string)
        except (VyOSAPIError, PermissionError) as e:
            raise ToolError(f"load failed: {e}")
        return ok(data=data)

    @mcp.tool()
    def vyos_merge_config(
        file: Optional[str] = None,
        string: Optional[str] = None,
        confirm_time: Optional[int] = None,
    ) -> Dict[str, Any]:
        """Merge a configuration file or string into the running configuration.

        Args:
            file: Path to a configuration file on the router.
            string: A configuration fragment in curly-brace format.
            confirm_time: If > 0, commit-confirm (reverts unless vyos_confirm_commit runs).
        """
        if not file and not string:
            raise ToolError("Provide either 'file' or 'string'.")
        try:
            api_client.check_writable("merge configuration")
            data = api_client.config_file(
                "merge", file=file, string=string, confirm_time=confirm_time
            )
        except (VyOSAPIError, PermissionError) as e:
            raise ToolError(f"merge failed: {e}")
        return ok(data=data, confirm_time=confirm_time)

    @mcp.tool()
    def vyos_confirm_commit() -> Dict[str, Any]:
        """Confirm a pending commit-confirm, stopping the auto-revert timer.

        Call this after a change applied with confirm_time once you have verified the
        router is still reachable and behaving correctly.
        """
        try:
            api_client.check_writable("confirm commit")
            data = api_client.config_file("confirm")
        except (VyOSAPIError, PermissionError) as e:
            raise ToolError(f"confirm failed: {e}")
        return ok(data=data)

    @mcp.tool()
    def vyos_reset(path: PathInput) -> Dict[str, Any]:
        """Run an operational `reset` command (e.g. clear a BGP session, flush a table).

        Example path: "ip bgp 192.0.2.11".

        Args:
            path: The reset command tokens, WITHOUT the leading word "reset".
        """
        tokens = normalize_path(path)
        if not tokens:
            raise ToolError("path must not be empty.")
        try:
            api_client.check_writable("reset")
            data = api_client.reset(tokens)
        except (VyOSAPIError, PermissionError) as e:
            raise ToolError(f"reset failed: {e}")
        return ok(data=data, path=tokens)

    @mcp.tool()
    def vyos_reconnect(interface: str) -> Dict[str, Any]:
        """Bring a connection-oriented interface down and up again (PPPoE, WWAN).

        Args:
            interface: Interface name, e.g. "pppoe0".
        """
        iface = interface.strip()
        if not iface:
            raise ToolError("interface must not be empty.")
        try:
            api_client.check_writable("reconnect interface")
            data = api_client.reconnect(["interface", iface])
        except (VyOSAPIError, PermissionError) as e:
            raise ToolError(f"reconnect failed: {e}")
        return ok(data=data, interface=iface)

    @mcp.tool()
    def vyos_reboot(confirm: bool = False, now: bool = True) -> Dict[str, Any]:
        """Reboot the VyOS router.

        WARNING: interrupts all traffic. Requires confirm=True and write access.

        Args:
            confirm: Must be explicitly True to proceed.
            now: Reboot immediately (default True).
        """
        if not confirm:
            raise ToolError("Reboot aborted: set confirm=True to proceed.")
        try:
            api_client.check_writable("reboot")
            data = api_client.reboot(["now"] if now else None)
        except (VyOSAPIError, PermissionError) as e:
            raise ToolError(f"reboot failed: {e}")
        return ok(data=data, status="rebooting")

    @mcp.tool()
    def vyos_poweroff(confirm: bool = False) -> Dict[str, Any]:
        """Power off the VyOS router.

        WARNING: the router must be powered back on manually. Requires confirm=True
        and write access.

        Args:
            confirm: Must be explicitly True to proceed.
        """
        if not confirm:
            raise ToolError("Poweroff aborted: set confirm=True to proceed.")
        try:
            api_client.check_writable("poweroff")
            data = api_client.poweroff(["now"])
        except (VyOSAPIError, PermissionError) as e:
            raise ToolError(f"poweroff failed: {e}")
        return ok(data=data, status="powering off")

    @mcp.tool()
    def vyos_image_add(url: str, confirm: bool = False) -> Dict[str, Any]:
        """Download and install a VyOS system image from a URL.

        Args:
            url: HTTPS URL of the VyOS ISO image.
            confirm: Must be explicitly True to proceed (large, state-changing operation).
        """
        if not confirm:
            raise ToolError("Image add aborted: set confirm=True to proceed.")
        if not url.strip():
            raise ToolError("url must not be empty.")
        try:
            api_client.check_writable("add image")
            data = api_client.image("add", url=url.strip())
        except (VyOSAPIError, PermissionError) as e:
            raise ToolError(f"image add failed: {e}")
        return ok(data=data, url=url.strip())

    @mcp.tool()
    def vyos_image_delete(name: str, confirm: bool = False) -> Dict[str, Any]:
        """Delete an installed VyOS system image by name.

        Args:
            name: Image name, e.g. "1.3-rolling-202006070117".
            confirm: Must be explicitly True to proceed.
        """
        if not confirm:
            raise ToolError("Image delete aborted: set confirm=True to proceed.")
        if not name.strip():
            raise ToolError("name must not be empty.")
        try:
            api_client.check_writable("delete image")
            data = api_client.image("delete", name=name.strip())
        except (VyOSAPIError, PermissionError) as e:
            raise ToolError(f"image delete failed: {e}")
        return ok(data=data, name=name.strip())
