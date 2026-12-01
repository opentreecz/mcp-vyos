"""Shared pytest fixtures for mcp_vyos tests."""

from __future__ import annotations

import pytest

from mcp_vyos.config import Config


@pytest.fixture
def config() -> Config:
    return Config(
        url="https://vyos.example",
        api_key="TEST-KEY",
        verify_ssl=False,
        timeout=5.0,
        readonly=False,
        rest_strict=False,
        ssh_enabled=False,
        ssh_host="vyos.example",
        ssh_port=22,
        ssh_user="vyos",
    )


@pytest.fixture
def readonly_config(config: Config) -> Config:
    config.readonly = True
    return config
