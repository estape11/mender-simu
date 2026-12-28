"""Mender Configure add-on: device-facing deviceconfig client.

A real device reports its configuration with the inventory script shipped
by `mender-configure-module` (``PUT /api/devices/v1/deviceconfig/configuration``
whenever the JWT or the stored JSON change). The configuration is a flat
``{key: "value"}`` object; values are strings.
"""

import logging
from typing import Any, Dict, Optional

import aiohttp

from .base import BaseClient
from .exceptions import AuthenticationError

logger = logging.getLogger(__name__)

CONFIGURATION_PATH = "/api/devices/v1/deviceconfig/configuration"


class DeviceConfigClient(BaseClient):
    """Reports and reads the device configuration (Configure add-on)."""

    def _headers(self, token: str) -> Dict[str, str]:
        return {
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        }

    async def report_configuration(
        self, token: str, configuration: Dict[str, Any]
    ) -> bool:
        """Replace the configuration stored for this device (204 on success).

        Raises ``AuthenticationError`` on 401 so the device re-authenticates.
        """
        await self._ensure_session()
        url = f"{self.server_url}{CONFIGURATION_PATH}"
        payload = {k: str(v) for k, v in configuration.items()}
        try:
            async with self._session.put(
                url, json=payload, headers=self._headers(token)
            ) as response:
                if response.status in (200, 204):
                    logger.debug("Configuration reported")
                    return True
                if response.status == 401:
                    raise AuthenticationError("Token expired")
                error_text = await response.text()
                logger.error(
                    f"Configuration report failed ({response.status}): {error_text}"
                )
                return False
        except aiohttp.ClientError as e:
            logger.error(f"Configuration report request failed: {e}")
            return False

    async def get_configuration(self, token: str) -> Optional[Dict[str, str]]:
        """Read back the configuration the server holds for this device."""
        await self._ensure_session()
        url = f"{self.server_url}{CONFIGURATION_PATH}"
        try:
            async with self._session.get(url, headers=self._headers(token)) as response:
                if response.status == 200:
                    data = await response.json()
                    return {k: str(v) for k, v in (data or {}).items()}
                if response.status == 401:
                    raise AuthenticationError("Token expired")
                if response.status == 404:
                    return {}
                error_text = await response.text()
                logger.error(
                    f"Configuration read failed ({response.status}): {error_text}"
                )
                return None
        except aiohttp.ClientError as e:
            logger.error(f"Configuration read request failed: {e}")
            return None
