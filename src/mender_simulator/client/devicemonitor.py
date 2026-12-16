"""Mender Monitor add-on: device-facing devicemonitor client.

The real `mender-monitor` daemon publishes the checks it runs
(``POST /api/devices/v1/devicemonitor/config``) and sends alerts whenever a
check detects a problem or recovers (``POST .../alert``). Both calls return
204; the alert list is capped at 128 entries per request.
"""

import logging
from typing import Any, Dict, List

import aiohttp

from .base import BaseClient
from .exceptions import AuthenticationError

logger = logging.getLogger(__name__)

CONFIG_PATH = "/api/devices/v1/devicemonitor/config"
ALERT_PATH = "/api/devices/v1/devicemonitor/alert"

#: Maximum entries per request (API: ``maxItems: 128``).
MAX_ITEMS = 128


class DeviceMonitorClient(BaseClient):
    """Publishes monitor checks and alerts (Monitor add-on)."""

    def _headers(self, token: str) -> Dict[str, str]:
        return {
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        }

    async def _post(self, token: str, path: str, items: List[Dict[str, Any]]) -> bool:
        if not items:
            return True
        await self._ensure_session()
        url = f"{self.server_url}{path}"
        ok = True
        for start in range(0, len(items), MAX_ITEMS):
            batch = items[start : start + MAX_ITEMS]
            try:
                async with self._session.post(
                    url, json=batch, headers=self._headers(token)
                ) as response:
                    if response.status in (200, 204):
                        continue
                    if response.status == 401:
                        raise AuthenticationError("Token expired")
                    error_text = await response.text()
                    logger.error(
                        f"Monitor POST {path} failed ({response.status}): "
                        f"{error_text}"
                    )
                    ok = False
            except aiohttp.ClientError as e:
                logger.error(f"Monitor POST {path} request failed: {e}")
                ok = False
        return ok

    async def send_config(self, token: str, checks: List[Dict[str, Any]]) -> bool:
        """Publish the checks this device runs (``[{name, type, status}]``)."""
        return await self._post(token, CONFIG_PATH, checks)

    async def send_alerts(self, token: str, alerts: List[Dict[str, Any]]) -> bool:
        """Send CRITICAL / OK alerts (``[{name, level, subject, timestamp}]``)."""
        return await self._post(token, ALERT_PATH, alerts)
