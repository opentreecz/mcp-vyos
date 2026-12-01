"""Configuration handling for mcp_vyos."""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Optional
from urllib.parse import urlparse

from dotenv import load_dotenv

# Load .env file if present in cwd or standard locations
load_dotenv()


def _bool_from_env(key: str, default: bool = False) -> bool:
    val = os.getenv(key)
    if val is None:
        return default
    return val.strip().lower() in ("1", "true", "yes", "on")


@dataclass
class Config:
    """VyOS MCP configuration settings."""

    # HTTPS API settings
    url: str
    api_key: str
    verify_ssl: bool
    timeout: float

    # Behavior
    readonly: bool = False
    rest_strict: bool = False

    # SSH settings
    ssh_enabled: bool = True
    ssh_host: str = "127.0.0.1"
    ssh_port: int = 22
    ssh_user: str = "vyos"
    ssh_key_path: Optional[str] = None
    ssh_key_passphrase: Optional[str] = None
    ssh_password: Optional[str] = None
    ssh_timeout: float = 20.0

    @classmethod
    def from_env(cls) -> Config:
        """Construct configuration from environment variables."""
        raw_url = os.getenv("VYOS_URL", "").strip().rstrip("/")
        if not raw_url:
            # Placeholder so the server can boot; active requests will then fail clearly.
            raw_url = "https://127.0.0.1"

        parsed = urlparse(raw_url)
        default_host = parsed.hostname or "127.0.0.1"

        ssh_host = os.getenv("VYOS_SSH_HOST", "").strip() or default_host
        try:
            ssh_port = int(os.getenv("VYOS_SSH_PORT", "22").strip())
        except ValueError:
            ssh_port = 22

        try:
            timeout = float(os.getenv("VYOS_TIMEOUT", "30").strip())
        except ValueError:
            timeout = 30.0

        try:
            ssh_timeout = float(os.getenv("VYOS_SSH_TIMEOUT", "20").strip())
        except ValueError:
            ssh_timeout = 20.0

        key_path = os.getenv("VYOS_SSH_KEY_PATH")
        if key_path:
            key_path = os.path.expanduser(key_path.strip())

        return cls(
            url=raw_url,
            api_key=os.getenv("VYOS_API_KEY", "").strip(),
            verify_ssl=_bool_from_env("VYOS_VERIFY_SSL", default=False),
            timeout=timeout,
            readonly=_bool_from_env("VYOS_READONLY", default=False),
            rest_strict=_bool_from_env("VYOS_REST_STRICT", default=False),
            ssh_enabled=_bool_from_env("VYOS_SSH_ENABLED", default=True),
            ssh_host=ssh_host,
            ssh_port=ssh_port,
            ssh_user=os.getenv("VYOS_SSH_USER", "").strip() or "vyos",
            ssh_key_path=key_path,
            ssh_key_passphrase=os.getenv("VYOS_SSH_KEY_PASSPHRASE") or None,
            ssh_password=os.getenv("VYOS_SSH_PASSWORD") or None,
            ssh_timeout=ssh_timeout,
        )


_config: Optional[Config] = None


def get_config() -> Config:
    """Get or initialize the singleton Config."""
    global _config
    if _config is None:
        _config = Config.from_env()
    return _config


def set_config(config: Config) -> None:
    """Override the singleton configuration (e.g. for testing)."""
    global _config
    _config = config
