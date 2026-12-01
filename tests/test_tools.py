"""Tests for path normalization and batch operation handling."""

from __future__ import annotations

import pytest
from mcp.server.fastmcp.exceptions import ToolError

from mcp_vyos.tools.common import normalize_path
from mcp_vyos.tools.config_core import _normalize_operations


def test_normalize_path_from_string():
    assert normalize_path("interfaces ethernet eth0 address") == [
        "interfaces", "ethernet", "eth0", "address"
    ]


def test_normalize_path_preserves_quoted_segment():
    assert normalize_path("firewall name 'My Rule' default-action") == [
        "firewall", "name", "My Rule", "default-action"
    ]


def test_normalize_path_from_list_coerces_strings():
    assert normalize_path(["system", "host-name", 123]) == ["system", "host-name", "123"]


def test_normalize_operations_appends_value():
    ops = _normalize_operations(
        [{"op": "set", "path": "interfaces dummy dum1 address", "value": "10.0.0.1/32"}]
    )
    assert ops == [
        {"op": "set", "path": ["interfaces", "dummy", "dum1", "address", "10.0.0.1/32"]}
    ]


def test_normalize_operations_rejects_bad_op():
    with pytest.raises(ToolError):
        _normalize_operations([{"op": "frobnicate", "path": ["x"]}])


def test_normalize_operations_rejects_empty_path():
    with pytest.raises(ToolError):
        _normalize_operations([{"op": "set", "path": []}])


def test_normalize_operations_rejects_empty_list():
    with pytest.raises(ToolError):
        _normalize_operations([])
