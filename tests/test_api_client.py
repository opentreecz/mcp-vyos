"""Tests for the VyOS API client and its success-envelope handling."""

from __future__ import annotations

import json

import pytest

from mcp_vyos.api_client import VyOSAPIClient, VyOSAPIError, VyOSEmptyConfigError


class FakeResponse:
    def __init__(self, status_code=200, payload=None, text=None):
        self.status_code = status_code
        self._payload = payload
        self.text = text if text is not None else json.dumps(payload or {})
        self.ok = 200 <= status_code < 400

    def json(self):
        if self._payload is None:
            raise ValueError("no json")
        return self._payload


def make_client(config, response, capture=None):
    client = VyOSAPIClient(config)

    def fake_post(url, files=None, verify=None, timeout=None):
        if capture is not None:
            capture["url"] = url
            capture["files"] = files
        return response

    client.session.post = fake_post  # type: ignore[assignment]
    return client


def test_call_unwraps_success(config):
    capture = {}
    resp = FakeResponse(payload={"success": True, "data": {"foo": "bar"}, "error": None})
    client = make_client(config, resp, capture)

    data = client.retrieve("showConfig", ["interfaces"])

    assert data == {"foo": "bar"}
    # The payload is sent as multipart form fields data + key.
    assert "data" in capture["files"]
    sent = json.loads(capture["files"]["data"][1])
    assert sent == {"op": "showConfig", "path": ["interfaces"]}
    assert capture["files"]["key"][1] == "TEST-KEY"


def test_call_raises_on_error_envelope(config):
    resp = FakeResponse(
        status_code=400, payload={"success": False, "data": None, "error": "bad path"}
    )
    client = make_client(config, resp)

    with pytest.raises(VyOSAPIError) as exc:
        client.retrieve("showConfig", ["nope"])
    assert "bad path" in str(exc.value)


def test_empty_config_is_distinct_error(config):
    resp = FakeResponse(
        status_code=400,
        payload={
            "success": False,
            "data": None,
            "error": "Configuration under specified path is empty",
        },
    )
    client = make_client(config, resp)

    with pytest.raises(VyOSEmptyConfigError):
        client.retrieve("showConfig", ["firewall", "ipv4", "forward"])


def test_auth_failure(config):
    resp = FakeResponse(status_code=401, payload={"success": False, "error": "unauthorized"})
    client = make_client(config, resp)

    with pytest.raises(VyOSAPIError) as exc:
        client.show(["interfaces"])
    assert exc.value.status_code == 401


def test_missing_api_key_raises(config):
    config.api_key = ""
    client = VyOSAPIClient(config)
    with pytest.raises(VyOSAPIError) as exc:
        client.show(["interfaces"])
    assert "API key" in str(exc.value)


def test_configure_batch_sends_list_with_confirm(config):
    capture = {}
    resp = FakeResponse(payload={"success": True, "data": None, "error": None})
    client = make_client(config, resp, capture)

    ops = [
        {"op": "set", "path": ["interfaces", "vxlan", "vxlan1", "vni", "1"]},
        {"op": "set", "path": ["interfaces", "vxlan", "vxlan1", "remote", "203.0.113.99"]},
    ]
    client.configure(ops, confirm_time=5)

    sent = json.loads(capture["files"]["data"][1])
    assert isinstance(sent, list) and len(sent) == 2
    assert capture["files"]["confirm_time"][1] == "5"
