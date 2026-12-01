"""Tests for configuration loading."""

from __future__ import annotations

import importlib


def test_from_env_defaults(monkeypatch):
    for key in list(__import__("os").environ):
        if key.startswith("VYOS_"):
            monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("VYOS_URL", "https://10.0.0.1:8443")
    monkeypatch.setenv("VYOS_API_KEY", "abc")

    config_mod = importlib.import_module("mcp_vyos.config")
    cfg = config_mod.Config.from_env()

    assert cfg.url == "https://10.0.0.1:8443"
    assert cfg.api_key == "abc"
    assert cfg.verify_ssl is False
    assert cfg.timeout == 30.0
    assert cfg.readonly is False
    assert cfg.ssh_enabled is True
    # SSH host defaults to the host in the URL.
    assert cfg.ssh_host == "10.0.0.1"
    assert cfg.ssh_user == "vyos"


def test_bool_and_overrides(monkeypatch):
    monkeypatch.setenv("VYOS_URL", "https://host")
    monkeypatch.setenv("VYOS_API_KEY", "k")
    monkeypatch.setenv("VYOS_READONLY", "true")
    monkeypatch.setenv("VYOS_VERIFY_SSL", "1")
    monkeypatch.setenv("VYOS_SSH_ENABLED", "no")
    monkeypatch.setenv("VYOS_SSH_HOST", "ssh.host")
    monkeypatch.setenv("VYOS_TIMEOUT", "not-a-number")

    config_mod = importlib.import_module("mcp_vyos.config")
    cfg = config_mod.Config.from_env()

    assert cfg.readonly is True
    assert cfg.verify_ssl is True
    assert cfg.ssh_enabled is False
    assert cfg.ssh_host == "ssh.host"
    assert cfg.timeout == 30.0  # invalid falls back to default
