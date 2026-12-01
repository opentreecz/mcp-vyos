"""HTTPS API client for VyOS.

VyOS exposes a small set of endpoints that all accept an HTTP POST with
``multipart/form-data`` containing a JSON ``data`` field and a plaintext ``key``
field, and return a uniform ``{"success": bool, "data": ..., "error": ...}``
envelope. The only exception is ``/info``, a public GET endpoint.

See https://docs.vyos.io/en/rolling/automation/vyos-api.html
"""

from __future__ import annotations

import json
import logging
from typing import Any, Dict, List, Optional, Union

import requests
import urllib3

from mcp_vyos.config import Config, get_config

logger = logging.getLogger("mcp_vyos.api_client")

# "Configuration under specified path is empty" is returned (HTTP 400) by
# showConfig for a valid-but-unconfigured path. Automation should treat it as
# "no configuration present" rather than a hard failure.
_EMPTY_CONFIG_MARKER = "configuration under specified path is empty"

Operation = Dict[str, Any]


class VyOSAPIError(Exception):
    """Exception raised when a VyOS API request fails."""

    def __init__(self, message: str, status_code: Optional[int] = None, response_text: str = ""):
        super().__init__(message)
        self.status_code = status_code
        self.response_text = response_text


class VyOSEmptyConfigError(VyOSAPIError):
    """Raised when showConfig targets a valid path that holds no configuration."""


class VyOSAPIClient:
    """REST client for the VyOS HTTPS API endpoints."""

    def __init__(self, config: Optional[Config] = None):
        self.config = config or get_config()
        self.session = requests.Session()
        if not self.config.verify_ssl:
            # Suppress InsecureRequestWarning so it never pollutes the stdio transport.
            urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

    # ------------------------------------------------------------------ helpers
    def _url(self, endpoint: str) -> str:
        base = self.config.url.rstrip("/")
        return f"{base}/{endpoint.strip().lstrip('/')}"

    def check_writable(self, action_description: str) -> None:
        """Raise if write operations are disabled (VYOS_READONLY=true)."""
        if self.config.readonly:
            raise PermissionError(
                f"Action '{action_description}' blocked: VyOS MCP is in READ-ONLY mode "
                "(VYOS_READONLY=true)."
            )

    # -------------------------------------------------------------- raw request
    def call(
        self,
        endpoint: str,
        data: Union[Operation, List[Operation]],
        extra_fields: Optional[Dict[str, Any]] = None,
    ) -> Any:
        """POST a command to a VyOS endpoint and return the unwrapped ``data``.

        Args:
            endpoint: Endpoint name, e.g. ``configure``, ``retrieve``, ``show``.
            data: A single operation dict or a list of operation dicts. Serialized
                into the ``data`` form field as JSON.
            extra_fields: Additional top-level form fields (e.g. ``confirm_time``).
        """
        if not self.config.api_key:
            raise VyOSAPIError(
                "No API key configured. Set VYOS_API_KEY and enable the REST API on VyOS "
                "(set service https api keys ... / set service https api rest)."
            )

        url = self._url(endpoint)
        form: Dict[str, Any] = {"data": json.dumps(data), "key": self.config.api_key}
        if extra_fields:
            for field_key, field_value in extra_fields.items():
                if field_value is not None:
                    form[field_key] = str(field_value)

        try:
            resp = self.session.post(
                url,
                files={k: (None, v) for k, v in form.items()},
                verify=self.config.verify_ssl,
                timeout=self.config.timeout,
            )
        except requests.exceptions.SSLError as e:
            raise VyOSAPIError(
                f"TLS verification failed connecting to {url}: {e}. "
                "Set VYOS_VERIFY_SSL=false for the self-signed certificate VyOS generates."
            ) from e
        except requests.exceptions.ConnectionError as e:
            raise VyOSAPIError(
                f"Failed to connect to VyOS at {url}: {e}. Check the IP, port, "
                "'set service https api rest', and network reachability."
            ) from e
        except requests.exceptions.Timeout as e:
            raise VyOSAPIError(
                f"Request to VyOS timed out after {self.config.timeout:g}s: {url}. "
                "Large commits can outlast the HTTP gateway; reconcile state with "
                "showConfig before retrying so an applied change is not replayed."
            ) from e
        except requests.exceptions.RequestException as e:
            raise VyOSAPIError(f"HTTP request error: {e}") from e

        return self._unwrap(endpoint, resp)

    def _unwrap(self, endpoint: str, resp: requests.Response) -> Any:
        """Validate the HTTP response and unwrap the VyOS success envelope."""
        payload: Any = None
        text = resp.text or ""
        try:
            payload = resp.json()
        except ValueError:
            payload = None

        if resp.status_code in (401, 403):
            raise VyOSAPIError(
                f"Authentication failed (HTTP {resp.status_code}): invalid VYOS_API_KEY.",
                status_code=resp.status_code,
                response_text=text[:500],
            )

        if isinstance(payload, dict) and "success" in payload:
            if payload.get("success"):
                return payload.get("data")
            error = str(payload.get("error") or "").strip()
            if _EMPTY_CONFIG_MARKER in error.lower():
                raise VyOSEmptyConfigError(
                    error or "Configuration under specified path is empty",
                    status_code=resp.status_code,
                    response_text=text[:500],
                )
            raise VyOSAPIError(
                f"VyOS API error on /{endpoint}: {error or 'unknown error'}",
                status_code=resp.status_code,
                response_text=text[:500],
            )

        if not resp.ok:
            raise VyOSAPIError(
                f"VyOS API returned HTTP {resp.status_code} for /{endpoint}: {text[:500]}",
                status_code=resp.status_code,
                response_text=text[:500],
            )

        # Non-enveloped response (unexpected, but return what we have).
        return payload if payload is not None else text

    # --------------------------------------------------------- public endpoints
    def info(self, version: bool = True, hostname: bool = True) -> Any:
        """GET the public /info endpoint (no authentication required)."""
        url = self._url("info")
        params = {"version": "1" if version else "0", "hostname": "1" if hostname else "0"}
        try:
            resp = self.session.get(
                url, params=params, verify=self.config.verify_ssl, timeout=self.config.timeout
            )
        except requests.exceptions.RequestException as e:
            raise VyOSAPIError(f"Failed to reach VyOS /info at {url}: {e}") from e
        return self._unwrap("info", resp)

    # ------------------------------------------------------- config convenience
    def configure(
        self,
        operations: Union[Operation, List[Operation]],
        confirm_time: Optional[int] = None,
    ) -> Any:
        """Apply set/delete/comment operations via /configure (commits immediately)."""
        extra = {"confirm_time": confirm_time} if confirm_time else None
        return self.call("configure", operations, extra_fields=extra)

    def retrieve(self, op: str, path: List[str]) -> Any:
        """Run a /retrieve operation (showConfig, returnValues, exists)."""
        return self.call("retrieve", {"op": op, "path": path})

    def show(self, path: List[str]) -> Any:
        """Run an operational-mode command via /show."""
        return self.call("show", {"op": "show", "path": path})

    def generate(self, path: List[str]) -> Any:
        """Run a generate command via /generate."""
        return self.call("generate", {"op": "generate", "path": path})

    def reset(self, path: List[str]) -> Any:
        return self.call("reset", {"op": "reset", "path": path})

    def reconnect(self, path: List[str]) -> Any:
        return self.call("reconnect", {"op": "reconnect", "path": path})

    def reboot(self, path: Optional[List[str]] = None) -> Any:
        return self.call("reboot", {"op": "reboot", "path": path or ["now"]})

    def poweroff(self, path: Optional[List[str]] = None) -> Any:
        return self.call("poweroff", {"op": "poweroff", "path": path or ["now"]})

    def image(self, op: str, **fields: Any) -> Any:
        payload: Operation = {"op": op}
        payload.update({k: v for k, v in fields.items() if v is not None})
        return self.call("image", payload)

    def config_file(
        self,
        op: str,
        file: Optional[str] = None,
        string: Optional[str] = None,
        confirm_time: Optional[int] = None,
    ) -> Any:
        payload: Operation = {"op": op}
        if file is not None:
            payload["file"] = file
        if string is not None:
            payload["string"] = string
        extra = {"confirm_time": confirm_time} if confirm_time else None
        return self.call("config-file", payload, extra_fields=extra)
