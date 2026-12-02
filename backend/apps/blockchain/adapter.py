"""Adapter boundary between Django and the Hyperledger Fabric SDK.

The Fabric Gateway client is intentionally isolated behind this adapter.
The rest of the Django application never imports a Fabric-specific class;
it only depends on the ``FabricAdapter`` protocol defined here.

Configuration comes from the environment (see the ``.env.example`` values):

    FABRIC_MODE=disabled|enabled
    FABRIC_GATEWAY_URL=http://127.0.0.1:8081
    FABRIC_GATEWAY_TOKEN=<optional JWT / enrollment token>
    FABRIC_TIMEOUT_SECONDS=15
    FABRIC_MAX_ATTEMPTS=5
"""

from __future__ import annotations

import os
import time
import requests
from typing import Any, Dict, List, Optional

DEFAULT_GATEWAY_URL = os.environ.get(
    "FABRIC_GATEWAY_URL", "http://127.0.0.1:8081"
)
DEFAULT_GATEWAY_TOKEN = os.environ.get("FABRIC_GATEWAY_TOKEN", "")
DEFAULT_TIMEOUT_SECONDS = int(os.environ.get("FABRIC_TIMEOUT_SECONDS", "15"))
DEFAULT_MAX_ATTEMPTS = int(os.environ.get("FABRIC_MAX_ATTEMPTS", "5"))


class FabricAdapterError(Exception):
    """Base class for adapter failures."""


class FabricModeDisabledError(FabricAdapterError):
    """Raised when the adapter is asked to run but Fabric is disabled."""


class FabricConnectionError(FabricAdapterError):
    """Raised when the Fabric network is unreachable."""


class FabricEndorsementError(FabricAdapterError):
    """Raised when an endorsement/transaction fails validation."""


class FabricCommitError(FabricAdapterError):
    """Raised when a transaction does not commit on the ledger."""


class FabricAdapter:
    """Protocol for communicating with a Fabric network.

    Production code should subclass this and implement the four
    protocol methods using the Fabric Gateway SDK that matches the
    actual network. The Django application only calls this interface.
    """

    def submit(self, chaincode: str, fcn: str, args: List[str]) -> Dict[str, Any]:
        """Submit a transaction to the Fabric network.

        Returns a dict that must contain at least a ``tx_id`` key.
        Raises ``FabricAdapterError`` subclasses on failure.
        """
        raise NotImplementedError

    def query(self, chaincode: str, fcn: str, args: List[str]) -> Dict[str, Any]:
        """Query state from the Fabric ledger."""
        raise NotImplementedError

    def query_transaction(self, tx_id: str) -> Dict[str, Any]:
        """Query the status/evidence of a transaction on the network."""
        raise NotImplementedError

    def close(self) -> None:
        """Release any pooled connections or gateways."""
        raise NotImplementedError


class DisabledFabricAdapter(FabricAdapter):
    """A no-op adapter used when Fabric is not configured/operational."""

    enabled = False

    def __init__(self) -> None:
        if self.enabled:
            raise FabricModeDisabledError(
                "Fabric is not configured. Set FABRIC_MODE=disabled or run "
                "the network; this adapter refuses to fabricate a result."
            )

    def submit(self, chaincode: str, fcn: str, args: List[str]) -> Dict[str, Any]:
        raise FabricModeDisabledError(
            "Fabric is not enabled. Contact the blockchain team before "
            "submission will be allowed."
        )

    def query(self, chaincode: str, fcn: str, args: List[str]) -> Dict[str, Any]:
        raise FabricModeDisabledError(
            "Fabric is not enabled, so no ledger query is possible."
        )

    def query_transaction(self, tx_id: str) -> Dict[str, Any]:
        raise FabricModeDisabledError(
            "Fabric is not enabled, so no transaction status is available."
        )

    def close(self) -> None:
        return None


def _resolve_gateway_url(role: Optional[str] = None) -> str:
    """Resolve the Gateway URL for a specific supply-chain role, falling back to default."""
    from django.conf import settings

    if role:
        normalized = role.strip().lower()
        role_urls = getattr(settings, "FABRIC_GATEWAY_URLS", None) or {}
        if isinstance(role_urls, dict) and role_urls.get(normalized):
            return str(role_urls[normalized]).rstrip("/")
        env_val = os.environ.get(f"FABRIC_GATEWAY_URL_{normalized.upper()}", "").strip()
        if env_val:
            return env_val.rstrip("/")
    return (
        getattr(settings, "FABRIC_GATEWAY_URL", "")
        or os.environ.get("FABRIC_GATEWAY_URL", "")
    ).rstrip("/")


class HttpFabricAdapter(FabricAdapter):
    """Client for the small Go service that uses Hyperledger's Gateway SDK."""

    enabled = True

    def __init__(self, role: Optional[str] = None) -> None:
        from django.conf import settings

        self.role = role
        self.base_url = _resolve_gateway_url(role)
        self.token = getattr(settings, "FABRIC_GATEWAY_TOKEN", "")
        self.timeout = int(getattr(settings, "FABRIC_TIMEOUT_SECONDS", 15))
        if not self.base_url or not self.token:
            raise FabricConnectionError(
                "FABRIC_GATEWAY_URL and FABRIC_GATEWAY_TOKEN are required when Fabric is enabled."
            )

    def _request(self, path: str, body=None):
        try:
            response = requests.request(
                "POST" if body is not None else "GET",
                f"{self.base_url}{path}",
                json=body,
                headers={"Authorization": f"Bearer {self.token}"},
                timeout=self.timeout,
            )
        except requests.RequestException as exc:
            raise FabricConnectionError(f"Fabric gateway is unavailable: {exc}") from exc
        try:
            data = response.json()
        except ValueError:
            data = {"error": response.text or "Invalid response from Fabric gateway."}
        if not response.ok:
            message = data.get("error", f"Fabric gateway returned HTTP {response.status_code}.")
            raise FabricAdapterError(message)
        return data

    def submit(self, chaincode: str, fcn: str, args: List[str]) -> Dict[str, Any]:
        return self._request("/submit", {"chaincode": chaincode, "function": fcn, "args": args})

    def query(self, chaincode: str, fcn: str, args: List[str]) -> Dict[str, Any]:
        return self._request("/query", {"chaincode": chaincode, "function": fcn, "args": args})

    def query_transaction(self, tx_id: str) -> Dict[str, Any]:
        from urllib.parse import quote

        return self._request(f"/transactions/{quote(tx_id, safe='')}")

    def close(self) -> None:
        return None


def get_adapter(role: Optional[str] = None) -> FabricAdapter:
    """Return the configured adapter implementation.

    The production deployment should replace this function (or the branch
    within it) with a real Fabric Gateway SDK client once the network is
    available. Until then the adapter runs in a strictly local, logged mode.
    """
    # Read at call time so Django settings (and override_settings in tests)
    # decide the mode, not the environment captured at import time.
    from django.conf import settings

    mode = (
        getattr(settings, "FABRIC_MODE", None)
        or os.environ.get("FABRIC_MODE", "disabled")
        or "disabled"
    ).strip().lower()

    if mode == "disabled":
        return DisabledFabricAdapter()
    if mode == "enabled":
        return HttpFabricAdapter(role=role)
    raise FabricModeDisabledError(f"Unsupported FABRIC_MODE: {mode}")
