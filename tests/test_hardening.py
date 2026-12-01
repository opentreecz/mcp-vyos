"""Tests for safety hardening: read-only enforcement and confirm gating."""

from __future__ import annotations

import pytest

from mcp_vyos.api_client import VyOSAPIClient


def test_check_writable_blocks_in_readonly(readonly_config):
    client = VyOSAPIClient(readonly_config)
    with pytest.raises(PermissionError) as exc:
        client.check_writable("set configuration")
    assert "READ-ONLY" in str(exc.value)


def test_check_writable_allows_when_writable(config):
    client = VyOSAPIClient(config)
    # Should not raise.
    client.check_writable("set configuration")


def test_configure_blocked_without_key_even_readonly(readonly_config):
    readonly_config.api_key = ""
    client = VyOSAPIClient(readonly_config)
    # check_writable is the first gate for write tools.
    with pytest.raises(PermissionError):
        client.check_writable("delete configuration")
