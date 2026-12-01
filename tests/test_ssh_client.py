"""Tests for the SSH client command wrapping."""

from __future__ import annotations

import pytest

from mcp_vyos.ssh_client import VyOSSSHClient, VyOSSSHError, _shell_quote


def test_shell_quote_escapes_single_quotes():
    assert _shell_quote("show 'x'") == "'show '\\''x'\\'''"


def test_execute_disabled_raises(config):
    config.ssh_enabled = False
    client = VyOSSSHClient(config)
    with pytest.raises(VyOSSSHError):
        client.execute_command("show interfaces")


def test_check_writable_readonly(readonly_config):
    readonly_config.ssh_enabled = True
    client = VyOSSSHClient(readonly_config)
    with pytest.raises(PermissionError):
        client.check_writable("write something")
