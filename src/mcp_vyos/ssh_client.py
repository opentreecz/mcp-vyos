"""SSH client for VyOS operational-mode commands and diagnostics.

The VyOS administrative user logs into ``vbash``, which interprets operational
commands (``show interfaces``, ``ping``, ``traceroute`` ...) directly. This client
is an optional fallback used when the HTTPS API is unavailable or for commands the
API does not expose. It does not drive configuration-mode edits; use the HTTPS
``/configure`` endpoint for those.
"""

from __future__ import annotations

import logging
import os
import socket
from typing import Any, Dict, Optional

import paramiko

from mcp_vyos.config import Config, get_config

logger = logging.getLogger("mcp_vyos.ssh_client")


class VyOSSSHError(Exception):
    """Exception raised for SSH connectivity or execution errors."""


class VyOSSSHClient:
    """SSH client for running operational commands on VyOS."""

    def __init__(self, config: Optional[Config] = None):
        self.config = config or get_config()
        self._client: Optional[paramiko.SSHClient] = None

    def _ensure_connected(self) -> paramiko.SSHClient:
        if not self.config.ssh_enabled:
            raise VyOSSSHError(
                "SSH is disabled. Set VYOS_SSH_ENABLED=true to use SSH features."
            )

        if self._client is not None:
            transport = self._client.get_transport()
            if transport is not None and transport.is_active():
                return self._client
            self.close()

        client = paramiko.SSHClient()
        client.set_missing_host_key_policy(paramiko.AutoAddPolicy())

        connect_kwargs: Dict[str, Any] = {
            "hostname": self.config.ssh_host,
            "port": self.config.ssh_port,
            "username": self.config.ssh_user,
            "timeout": self.config.ssh_timeout,
            "banner_timeout": self.config.ssh_timeout,
        }

        if self.config.ssh_key_path and os.path.exists(self.config.ssh_key_path):
            connect_kwargs["key_filename"] = self.config.ssh_key_path
            if self.config.ssh_key_passphrase:
                connect_kwargs["passphrase"] = self.config.ssh_key_passphrase
        elif self.config.ssh_password:
            connect_kwargs["password"] = self.config.ssh_password
        else:
            connect_kwargs["look_for_keys"] = True

        try:
            client.connect(**connect_kwargs)
            self._client = client
            return client
        except Exception as e:
            self._client = None
            raise VyOSSSHError(
                f"Failed to connect via SSH to {self.config.ssh_user}@{self.config.ssh_host}:"
                f"{self.config.ssh_port}: {e}"
            ) from e

    def close(self) -> None:
        """Close the current SSH session."""
        if self._client is not None:
            try:
                self._client.close()
            except Exception:
                pass
            self._client = None

    def check_writable(self, action_description: str) -> None:
        """Raise if write operations are disabled (VYOS_READONLY=true)."""
        if self.config.readonly:
            raise PermissionError(
                f"Action '{action_description}' blocked: VyOS MCP is in READ-ONLY mode "
                "(VYOS_READONLY=true)."
            )

    def execute_command(self, command: str, timeout: Optional[float] = None) -> Dict[str, Any]:
        """Run an operational command in the VyOS vbash shell.

        Returns a dict with ``command``, ``stdout``, ``stderr``, ``exit_code`` and ``success``.
        """
        client = self._ensure_connected()
        cmd_timeout = timeout or self.config.ssh_timeout

        # The vyos user's login shell (vbash) interprets operational commands.
        # Request an interactive login shell so the op-mode command wrappers load.
        wrapped = f"vbash -ic {_shell_quote(command)}"

        try:
            _stdin, stdout, stderr = client.exec_command(wrapped, timeout=cmd_timeout)
            out = stdout.read().decode("utf-8", errors="replace")
            err = stderr.read().decode("utf-8", errors="replace")
            exit_code = stdout.channel.recv_exit_status()
            return {
                "command": command,
                "stdout": out,
                "stderr": err,
                "exit_code": exit_code,
                "success": exit_code == 0,
            }
        except socket.timeout as e:
            raise VyOSSSHError(
                f"SSH command timed out after {cmd_timeout:g}s running '{command}' "
                "(pass a larger timeout for long-running commands)."
            ) from e
        except Exception as e:
            raise VyOSSSHError(
                f"SSH execution error running '{command}': {type(e).__name__}: {e}"
            ) from e


def _shell_quote(value: str) -> str:
    """Single-quote a string for safe embedding in a shell command."""
    return "'" + value.replace("'", "'\\''") + "'"
