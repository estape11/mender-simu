"""Mender Inventory Client."""

import asyncio
import logging
import random
from typing import Any, Dict, List, Mapping, Optional

import aiohttp

from .base import BaseClient
from .exceptions import AuthenticationError

logger = logging.getLogger(__name__)

#: Retries of an inventory submission answered with HTTP 429.
RATE_LIMIT_RETRIES = 3
#: Base delay (seconds) of the exponential backoff between those retries.
RATE_LIMIT_BASE_DELAY = 0.3


def retry_delay(attempt: int, headers: Mapping[str, str]) -> float:
    """Seconds to wait before retrying a rate-limited request.

    Honours ``Retry-After`` (delay-seconds form) when the server sends it.
    hosted.mender.io does not (checked 2026-12-09: the 429 has an empty
    body and no ``Retry-After`` / ``RateLimit-*`` headers; the limit is on
    concurrent inventory writes per tenant, not on the request rate), so
    the fallback is an exponential backoff with +/-50% jitter: enough to
    spread devices that polled in lockstep without waiting a whole poll.
    """
    retry_after = headers.get("Retry-After")
    if retry_after:
        try:
            return max(0.0, float(retry_after))
        except ValueError:
            pass  # HTTP-date form: not worth parsing, use the backoff
    return RATE_LIMIT_BASE_DELAY * (2**attempt) * random.uniform(0.5, 1.5)


class InventoryClient(BaseClient):
    """Handles device inventory updates with Mender server."""

    def _format_inventory(self, inventory_data: Dict[str, Any]) -> List[Dict[str, Any]]:
        """
        Format inventory data for Mender API.

        Mender expects inventory as a list of {name, value} objects.
        """
        formatted = []
        for key, value in inventory_data.items():
            if isinstance(value, list):
                # Lists are sent as-is
                formatted.append({"name": key, "value": value})
            elif isinstance(value, bool):
                formatted.append({"name": key, "value": str(value).lower()})
            else:
                formatted.append({"name": key, "value": str(value)})
        return formatted

    async def _submit(
        self, method: str, verb: str, token: str, inventory_data: Dict[str, Any]
    ) -> bool:
        """Send the inventory with ``method`` (patch/put), retrying on 429.

        Returns True on HTTP 200, False on any other outcome except 401,
        which raises ``AuthenticationError`` so the device re-authenticates.
        """
        await self._ensure_session()

        url = f"{self.server_url}/api/devices/v1/inventory/device/attributes"

        headers = {
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        }

        formatted_inventory = self._format_inventory(inventory_data)
        request = getattr(self._session, method)

        for attempt in range(RATE_LIMIT_RETRIES + 1):
            delay = 0.0
            try:
                async with request(
                    url, json=formatted_inventory, headers=headers
                ) as response:
                    if response.status == 200:
                        logger.debug(f"Inventory {verb} successful")
                        return True
                    elif response.status == 401:
                        logger.warning("Authentication token expired or invalid")
                        raise AuthenticationError("Token expired")
                    elif response.status == 429 and attempt < RATE_LIMIT_RETRIES:
                        delay = retry_delay(attempt, response.headers)
                        logger.warning(
                            f"Inventory {verb} rate limited (429); retry "
                            f"{attempt + 1}/{RATE_LIMIT_RETRIES} in {delay:.1f}s"
                        )
                    else:
                        error_text = await response.text()
                        logger.error(
                            f"Inventory {verb} failed ({response.status}): "
                            f"{error_text}"
                        )
                        return False

            except aiohttp.ClientError as e:
                logger.error(f"Inventory {verb} request failed: {e}")
                return False

            # Outside the response context so the connection is released
            # while we wait.
            await asyncio.sleep(delay)

        return False

    async def update_inventory(
        self, token: str, inventory_data: Dict[str, Any]
    ) -> bool:
        """
        Send inventory update to Mender server (PATCH).

        Args:
            token: Authentication JWT token
            inventory_data: Device inventory attributes

        Returns:
            True if successful, False otherwise
        """
        return await self._submit("patch", "update", token, inventory_data)

    async def replace_inventory(
        self, token: str, inventory_data: Dict[str, Any]
    ) -> bool:
        """
        Replace the full device inventory on the server (PUT).

        This is what the real Mender client does on every submission. It is
        required for System tier devices: the server only ingests the
        orchestrator component attributes on full replaces — partial updates
        (PATCH) drop them by design.

        Args:
            token: Authentication JWT token
            inventory_data: Device inventory attributes

        Returns:
            True if successful, False otherwise
        """
        return await self._submit("put", "replace", token, inventory_data)

    async def get_inventory(self, token: str) -> Optional[Dict[str, Any]]:
        """
        Get current device inventory from server.

        Args:
            token: Authentication JWT token

        Returns:
            Inventory data dict or None if failed
        """
        await self._ensure_session()

        url = f"{self.server_url}/api/devices/v1/inventory/device/attributes"

        headers = {"Authorization": f"Bearer {token}"}

        try:
            async with self._session.get(url, headers=headers) as response:
                if response.status == 200:
                    data = await response.json()
                    # Convert from list format back to dict
                    return {item["name"]: item["value"] for item in data}
                else:
                    return None

        except aiohttp.ClientError as e:
            logger.error(f"Get inventory request failed: {e}")
            return None
