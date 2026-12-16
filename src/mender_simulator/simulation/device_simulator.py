"""Device simulator for handling update lifecycle."""

import asyncio
import logging
import random
import uuid
from datetime import datetime
from typing import Optional, List, Dict, Any

import aiohttp

from ..db.models import Device, DeviceStatus, DeploymentStatus
from ..db.database import DatabaseManager
from ..client.base import DEFAULT_TIMEOUT
from ..client.auth import AuthClient
from ..client.inventory import InventoryClient
from ..client.deployments import DeploymentsClient, DeploymentState, Deployment
from ..client.deviceconfig import DeviceConfigClient
from ..client.devicemonitor import DeviceMonitorClient
from ..client.deviceconnect import DeviceConnectClient
from ..client.preauth import PreauthClient
from ..client.exceptions import AuthenticationError
from ..utils.config import Config
from .. import __version__
from .configure import (
    CONFIGURE_UPDATE_MODULE,
    CONFIGURE_VERSION_ATTR,
    ConfigurationError,
    initial_configuration,
    is_configuration_deployment,
    parse_configuration_artifact,
)
from .connect_session import (
    DEFAULT_MAX_SHELLS,
    DEFAULT_RECONNECT_MAX_S,
    ConnectSession,
)
from .monitor import (
    DEFAULT_INCIDENT_RATE,
    DEFAULT_RECOVERY_POLLS,
    MonitorEngine,
    checks_for_profile,
)
from .vfs import VirtualFS, build_device_fs
from .profiles import IndustryProfile

#: Relative jitter applied to every wait between polls (+/-10%), so that
#: devices accepted together drift apart instead of hitting the server in
#: lockstep (hosted answers 429 to concurrent inventory writes).
POLL_JITTER = 0.1


def _get_host_mac() -> str:
    """Return the MAC address of the host machine."""
    mac = uuid.getnode()
    return ":".join(f"{(mac >> (8 * i)) & 0xFF:02x}" for i in reversed(range(6)))


logger = logging.getLogger(__name__)


class DeviceSimulator:
    """Simulates a single Mender device's behavior."""

    def __init__(
        self,
        device: Device,
        profile: IndustryProfile,
        config: Config,
        db: DatabaseManager,
        session: Optional[aiohttp.ClientSession] = None,
    ):
        self.device = device
        self.profile = profile
        self.config = config
        self.db = db

        # Share a single aiohttp session across all clients for this device
        self._session: Optional[aiohttp.ClientSession] = session
        self._owns_session = session is None

        self.auth_client = AuthClient(
            config.server.url, config.server.tenant_token, session=self._session
        )
        self.inventory_client = InventoryClient(
            config.server.url, session=self._session
        )
        self.deployments_client = DeploymentsClient(
            config.server.url, session=self._session
        )

        # Preauth client for self-healing after decommission
        pat = config.server.personal_access_token
        industry_cfg = config.industries.get(device.industry_profile)
        self._tier = industry_cfg.tier if industry_cfg else "standard"
        self._preauth_enabled = bool(pat and industry_cfg and industry_cfg.preauth)
        self._preauth_client: Optional[PreauthClient] = (
            PreauthClient(config.server.url, pat, session=self._session)
            if self._preauth_enabled
            else None
        )

        # Configure add-on: report the device configuration and accept
        # configuration deployments (see docs/addons-simulation.md).
        self._configure_enabled = config.simulator.addons.configure.applies_to(
            device.industry_profile
        )
        self.deviceconfig_client: Optional[DeviceConfigClient] = (
            DeviceConfigClient(config.server.url, session=self._session)
            if self._configure_enabled
            else None
        )
        # JWT under which the configuration was last reported: like the real
        # inventory script, report again only when the token (or the
        # configuration) changes.
        self._config_reported_token: Optional[str] = None

        # Monitor add-on: checks per profile and incidents (random or
        # scheduled in simulator.addons.monitor.incidents for this device).
        monitor_cfg = config.simulator.addons.monitor
        self._monitor_enabled = monitor_cfg.applies_to(device.industry_profile)
        self.devicemonitor_client: Optional[DeviceMonitorClient] = (
            DeviceMonitorClient(config.server.url, session=self._session)
            if self._monitor_enabled
            else None
        )
        self._monitor: Optional[MonitorEngine] = (
            MonitorEngine(
                checks_for_profile(profile.profile_key),
                incident_rate=float(
                    monitor_cfg.options.get("incident_rate", DEFAULT_INCIDENT_RATE)
                ),
                recovery_polls=int(
                    monitor_cfg.options.get("recovery_polls", DEFAULT_RECOVERY_POLLS)
                ),
                scheduled=[
                    entry
                    for entry in (monitor_cfg.options.get("incidents") or [])
                    if self._targets_me(entry.get("device_id", ""))
                ],
            )
            if self._monitor_enabled
            else None
        )
        self._monitor_config_token: Optional[str] = None

        # Troubleshoot add-on (mender-connect): websocket with a fake shell
        # and file transfer on a virtual filesystem. The orchestrator may
        # clear ``connect_enabled`` to honour ``max_devices``.
        connect_cfg = config.simulator.addons.troubleshoot
        self.connect_enabled = connect_cfg.applies_to(device.industry_profile)
        self.deviceconnect_client: Optional[DeviceConnectClient] = (
            DeviceConnectClient(config.server.url, session=self._session)
            if self.connect_enabled
            else None
        )
        self._connect_session: Optional[ConnectSession] = None
        self._connect_task: Optional[asyncio.Task] = None

        self._running = False
        self._current_deployment: Optional[Deployment] = None
        self._force_poll_event = asyncio.Event()
        self._host_mac = _get_host_mac()

    async def start(self) -> None:
        """Start the device simulation loop."""
        self._running = True
        logger.info(f"Device {self.device.device_id} starting simulation")

        # Create shared session if we own it, and inject into clients
        if self._owns_session:
            self._session = aiohttp.ClientSession(timeout=DEFAULT_TIMEOUT)
            self.auth_client._session = self._session
            self.auth_client._owns_session = False
            self.inventory_client._session = self._session
            self.inventory_client._owns_session = False
            self.deployments_client._session = self._session
            self.deployments_client._owns_session = False
            if self._preauth_client:
                self._preauth_client._session = self._session
                self._preauth_client._owns_session = False
            if self.deviceconfig_client:
                self.deviceconfig_client._session = self._session
                self.deviceconfig_client._owns_session = False
            if self.devicemonitor_client:
                self.devicemonitor_client._session = self._session
                self.devicemonitor_client._owns_session = False
            if self.deviceconnect_client:
                self.deviceconnect_client._session = self._session
                self.deviceconnect_client._owns_session = False

        try:
            # Initial authentication
            if not await self._authenticate():
                logger.warning(
                    f"Device {self.device.device_id} failed initial auth, "
                    "will retry on next poll"
                )

            # Troubleshoot add-on: keep the mender-connect websocket open
            if self.connect_enabled and self.deviceconnect_client:
                self._connect_session = self._build_connect_session()
                self._connect_task = asyncio.create_task(self._connect_session.run())

            # Main simulation loop
            while self._running:
                await self._poll_cycle()
                # Wait for poll_interval or force_poll signal
                try:
                    await asyncio.wait_for(
                        self._force_poll_event.wait(),
                        timeout=self._next_poll_delay(),
                    )
                    # Force poll was triggered
                    self._force_poll_event.clear()
                    logger.info(
                        f"Device {self.device.device_id} - Force poll triggered"
                    )
                except asyncio.TimeoutError:
                    # Normal timeout, continue with next poll
                    pass

        except asyncio.CancelledError:
            logger.info(f"Device {self.device.device_id} simulation cancelled")
        finally:
            await self._cleanup()

    def force_poll(self) -> None:
        """Trigger an immediate poll cycle."""
        self._force_poll_event.set()

    async def stop(self) -> None:
        """Stop the device simulation."""
        self._running = False
        logger.info(f"Device {self.device.device_id} stopping")

    async def _cleanup(self) -> None:
        """Clean up resources."""
        if self._connect_session is not None:
            await self._connect_session.stop()
        if self._connect_task is not None:
            self._connect_task.cancel()
            try:
                await self._connect_task
            except (asyncio.CancelledError, Exception):
                pass
            self._connect_task = None
        if self._owns_session and self._session and not self._session.closed:
            await self._session.close()
        else:
            await self.auth_client.close()
            await self.inventory_client.close()
            await self.deployments_client.close()
            if self.deviceconfig_client:
                await self.deviceconfig_client.close()
            if self.devicemonitor_client:
                await self.devicemonitor_client.close()

    async def _authenticate(self) -> bool:
        """Authenticate device with Mender server.

        If authentication fails and preauth is enabled, re-preauthorizes the
        device (handles the case where the device was decommissioned) and
        retries once.
        """
        logger.debug(f"Device {self.device.device_id} authenticating")

        token = await self.auth_client.authenticate(
            self.device.identity_data,
            self.device.rsa_public_key,
            self.device.rsa_private_key,
            tier=self._tier,
        )

        if token:
            self.device.auth_token = token
            await self.db.update_device_auth_token(self.device.device_id, token)
            logger.info(f"Device {self.device.device_id} authenticated successfully")
            return True

        # Auth failed — try to re-preauthorize and retry once
        if self._preauth_client:
            logger.info(
                f"Device {self.device.device_id} auth failed, "
                "attempting re-preauthorization..."
            )
            preauth_ok = await self._preauth_client.preauthorize_device(
                self.device.identity_data,
                self.device.rsa_public_key,
                tier=self._tier,
            )
            if preauth_ok:
                token = await self.auth_client.authenticate(
                    self.device.identity_data,
                    self.device.rsa_public_key,
                    self.device.rsa_private_key,
                    tier=self._tier,
                )
                if token:
                    self.device.auth_token = token
                    await self.db.update_device_auth_token(self.device.device_id, token)
                    logger.info(
                        f"Device {self.device.device_id} re-preauthorized and "
                        "authenticated successfully"
                    )
                    return True

        return False

    def _next_poll_delay(self) -> float:
        """Seconds until the next poll: ``poll_interval`` +/- ``POLL_JITTER``."""
        interval = self.config.server.poll_interval
        return interval * random.uniform(1 - POLL_JITTER, 1 + POLL_JITTER)

    async def _poll_cycle(self) -> None:
        """Execute one polling cycle."""
        # Ensure we have valid auth
        if not self.device.auth_token:
            if not await self._authenticate():
                return

        # Update last poll time
        await self.db.update_last_poll(self.device.device_id)

        try:
            # Send inventory update
            await self._update_inventory()

            # Configure add-on: report the configuration (once per JWT)
            await self._report_configuration()

            # Monitor add-on: publish the checks (once per JWT) and alerts
            await self._monitor_tick()

            # Check for deployments
            deployment = await self._check_deployment()
            if deployment:
                await self._process_deployment(deployment)

        except AuthenticationError:
            # Token expired or device decommissioned, clear token and re-auth next cycle
            logger.warning(
                f"Device {self.device.device_id} token invalid, will re-authenticate"
            )
            self.device.auth_token = None
            await self.db.update_device_auth_token(self.device.device_id, None)

    async def _update_inventory(self) -> None:
        """Update device inventory on server."""
        if not self.device.auth_token:
            return

        # Update only telemetry, keep static attributes
        inventory = self.profile.update_telemetry(self.device.inventory_data)
        inventory["simulator_version"] = __version__
        inventory["host_mac"] = self._host_mac
        inventory.update(self._inventory_extras())
        self.device.inventory_data = inventory

        success = await self._submit_inventory(inventory)

        if success:
            await self.db.save_device(self.device)
            logger.debug(f"Device {self.device.device_id} telemetry updated")

    async def _submit_inventory(self, inventory: Dict[str, Any]) -> bool:
        """Send inventory to the server (hook: standard devices use PATCH)."""
        return await self.inventory_client.update_inventory(
            self.device.auth_token, inventory
        )

    def _inventory_extras(self) -> Dict[str, Any]:
        """Extra inventory attributes merged on every poll (hook for subclasses)."""
        return {"update_modules": self._update_modules()}

    def _update_modules(self) -> List[str]:
        """Update modules this device advertises (``update_modules``)."""
        modules = ["rootfs-image"]
        if self._configure_enabled:
            modules.append(CONFIGURE_UPDATE_MODULE)
        return sorted(modules)

    def _targets_me(self, device_id: str) -> bool:
        """True if ``device_id`` names this device (internal id or identity)."""
        return device_id == self.device.device_id or device_id in set(
            self.device.identity_data.values()
        )

    # ------------------------------------------------------------------ #
    # Troubleshoot add-on (mender-connect)                               #
    # ------------------------------------------------------------------ #
    def _build_connect_session(self) -> ConnectSession:
        options = self.config.simulator.addons.troubleshoot.options
        return ConnectSession(
            device_id=self.device.device_id,
            hostname=str(
                self.device.inventory_data.get("hostname", self.device.device_id)
            ),
            client=self.deviceconnect_client,
            token_getter=lambda: self.device.auth_token,
            fs_builder=self._build_vfs,
            inventory_getter=self._shell_inventory,
            components_getter=lambda: self.device.components_data,
            on_check_update=self.force_poll,
            on_send_inventory=self.force_poll,
            file_transfer=bool(options.get("file_transfer", True)),
            max_shells=int(options.get("max_shells", DEFAULT_MAX_SHELLS)),
            reconnect_max_s=float(
                options.get("reconnect_max_s", DEFAULT_RECONNECT_MAX_S)
            ),
        )

    def _shell_inventory(self) -> Dict[str, Any]:
        """Inventory as the shell and VFS see it (no telemetry side effects)."""
        return {
            **self.device.inventory_data,
            "update_modules": self._update_modules(),
        }

    def _build_vfs(self) -> VirtualFS:
        """The device's virtual filesystem, from its current state."""
        return build_device_fs(
            hostname=str(
                self.device.inventory_data.get("hostname", self.device.device_id)
            ),
            inventory=self._shell_inventory(),
            server_url=self.config.server.url,
            components=self.device.components_data or None,
            config_data=self.device.config_data if self._configure_enabled else None,
            monitor_checks=self._monitor.config_payload() if self._monitor else None,
            identity=self.device.identity_data,
        )

    @property
    def connect_session(self) -> Optional[ConnectSession]:
        return self._connect_session

    # ------------------------------------------------------------------ #
    # Monitor add-on                                                     #
    # ------------------------------------------------------------------ #
    async def _monitor_tick(self) -> List[Dict[str, Any]]:
        """One poll of the Monitor add-on: config once per JWT, then alerts."""
        if not self._monitor or not self.devicemonitor_client:
            return []
        if not self.device.auth_token:
            return []
        token = self.device.auth_token
        if self._monitor_config_token != token:
            if await self.devicemonitor_client.send_config(
                token, self._monitor.config_payload()
            ):
                self._monitor_config_token = token
                logger.info(
                    f"Device {self.device.device_id} - monitor checks published "
                    f"({len(self._monitor.checks)})"
                )
        alerts = self._monitor.tick()
        if alerts:
            sent = await self.devicemonitor_client.send_alerts(token, alerts)
            for alert in alerts:
                logger.log(
                    logging.WARNING if alert["level"] == "CRITICAL" else logging.INFO,
                    f"Device {self.device.device_id} - monitor {alert['level']}: "
                    f"{alert['name']}" + ("" if sent else " (send failed)"),
                )
        return alerts

    # ------------------------------------------------------------------ #
    # Configure add-on                                                   #
    # ------------------------------------------------------------------ #
    def _ensure_initial_configuration(self) -> bool:
        """Seed ``config_data`` from the profile; True if it was created."""
        if self.device.config_data:
            return False
        industry_cfg = self.config.industries.get(self.device.industry_profile)
        if industry_cfg is None:
            return False
        self.device.config_data = initial_configuration(
            industry_cfg, self.profile.profile_key, self.config.server.poll_interval
        )
        return True

    async def _report_configuration(self, force: bool = False) -> bool:
        """Report the device configuration to deviceconfig (Configure add-on).

        Reports when the add-on is on and the configuration has not been
        reported under the current JWT yet (or ``force``), mirroring the
        checksum logic of the real inventory script.
        """
        if not self.deviceconfig_client or not self.device.auth_token:
            return False
        if self._ensure_initial_configuration():
            await self.db.save_device(self.device)
        if not force and self._config_reported_token == self.device.auth_token:
            return False
        ok = await self.deviceconfig_client.report_configuration(
            self.device.auth_token, self.device.config_data
        )
        if ok:
            self._config_reported_token = self.device.auth_token
            logger.info(
                f"Device {self.device.device_id} - configuration reported "
                f"({len(self.device.config_data)} keys)"
            )
        return ok

    def _configuration_provides(self) -> Dict[str, str]:
        """Provides to declare in deployments/next for the Configure add-on."""
        version = self.device.inventory_data.get(CONFIGURE_VERSION_ATTR)
        return {CONFIGURE_VERSION_ATTR: version} if version else {}

    def _apply_configuration_provides(self, deployment: Deployment) -> None:
        """Record a successful configuration install in the inventory.

        Like the real client: the installed artifact becomes the current
        ``artifact_name`` and the module's provides key tracks it.
        """
        self.device.inventory_data["artifact_name"] = deployment.artifact_name
        self.device.inventory_data[CONFIGURE_VERSION_ATTR] = deployment.artifact_name

    async def _process_configuration_deployment(self, deployment: Deployment) -> None:
        """Process a server-generated configuration deployment.

        downloading (fetch + parse the ``mender-configure`` header) →
        installing → success (apply + report) or failure (rollback: the
        configuration does not change). No reboot: the module answers
        ``NeedsArtifactReboot: No``.
        """
        logger.info(
            f"Device {self.device.device_id} processing configuration "
            f"deployment {deployment.id} - {deployment.artifact_name}"
        )
        self._current_deployment = deployment
        self.device.current_status = DeviceStatus.UPDATING
        await self.db.update_device_status(self.device.device_id, DeviceStatus.UPDATING)

        status = DeploymentStatus(
            device_id=self.device.device_id,
            deployment_id=deployment.id,
            artifact_name=deployment.artifact_name,
            status="downloading",
        )
        await self.db.save_deployment_status(status)
        will_succeed = random.random() < self.config.simulator.success_rate

        try:
            new_config = await self._stage_download_configuration(deployment, status)
            await self._stage_installing(deployment, status)
            if will_succeed:
                await self._stage_configuration_success(deployment, status, new_config)
            else:
                await self._stage_failure(
                    deployment,
                    status,
                    "mender-configure: apply-device-config.d script returned "
                    "exit code 1; previous configuration restored",
                )
        except Exception as e:
            logger.error(f"Configuration deployment error: {e}")
            await self._stage_failure(deployment, status, str(e))
        finally:
            self._current_deployment = None
            self.device.current_status = DeviceStatus.IDLE
            await self.db.update_device_status(self.device.device_id, DeviceStatus.IDLE)

    async def _stage_download_configuration(
        self, deployment: Deployment, status: DeploymentStatus
    ) -> Dict[str, str]:
        """Fetch the configuration artifact and read the configuration."""
        logger.info(
            f"Device {self.device.device_id} - DOWNLOADING configuration "
            f"{deployment.artifact_name}"
        )
        await self.deployments_client.update_deployment_status(
            self.device.auth_token, deployment.id, DeploymentState.DOWNLOADING
        )
        artifact = await self.deployments_client.fetch_artifact(deployment.artifact_uri)
        if artifact is None:
            raise RuntimeError(
                f"configuration artifact download failed ({deployment.artifact_name})"
            )
        try:
            new_config = parse_configuration_artifact(artifact)
        except ConfigurationError as e:
            raise RuntimeError(
                f"invalid configuration artifact {deployment.artifact_name}: {e}"
            )
        status.progress = 100
        await self.db.save_deployment_status(status)
        return new_config

    async def _stage_configuration_success(
        self,
        deployment: Deployment,
        status: DeploymentStatus,
        new_config: Dict[str, str],
    ) -> None:
        """Apply the configuration, report SUCCESS and re-report the config."""
        logger.info(
            f"Device {self.device.device_id} - SUCCESS - configuration "
            f"{deployment.artifact_name} applied ({len(new_config)} keys)"
        )
        await self.deployments_client.update_deployment_status(
            self.device.auth_token, deployment.id, DeploymentState.SUCCESS
        )
        status.status = "success"
        status.completed_at = datetime.utcnow()
        await self.db.save_deployment_status(status)

        self.device.config_data = new_config
        self._apply_configuration_provides(deployment)
        await self.db.save_device(self.device)

        await self._submit_inventory(
            {**self.device.inventory_data, **self._inventory_extras()}
        )
        await self._report_configuration(force=True)

    async def _check_deployment(self) -> Optional[Deployment]:
        """Check for pending deployments."""
        if not self.device.auth_token:
            return None

        device_provides = {
            "device_type": self.device.inventory_data.get("device_type", "unknown"),
            "artifact_name": self.device.inventory_data.get("artifact_name", "unknown"),
        }
        checksum = self.device.inventory_data.get("rootfs-image.checksum")
        if checksum:
            device_provides["rootfs-image.checksum"] = checksum
        device_provides.update(self._configuration_provides())

        return await self.deployments_client.check_for_deployment(
            self.device.auth_token, device_provides
        )

    async def _process_deployment(self, deployment: Deployment) -> None:
        """Process a deployment through all stages."""
        if is_configuration_deployment(deployment):
            await self._process_configuration_deployment(deployment)
            return
        logger.info(
            f"Device {self.device.device_id} processing deployment "
            f"{deployment.id} - {deployment.artifact_name}"
        )

        self._current_deployment = deployment
        self.device.current_status = DeviceStatus.UPDATING
        await self.db.update_device_status(self.device.device_id, DeviceStatus.UPDATING)

        # Create deployment status record
        status = DeploymentStatus(
            device_id=self.device.device_id,
            deployment_id=deployment.id,
            artifact_name=deployment.artifact_name,
            status="downloading",
        )
        await self.db.save_deployment_status(status)

        # Determine if this update will succeed
        # Use config success_rate if set, otherwise use industry-specific rate
        success_rate = self.config.simulator.success_rate
        will_succeed = random.random() < success_rate

        try:
            # Stage 1: Downloading
            await self._stage_downloading(deployment, status)

            # Stage 2: Installing
            await self._stage_installing(deployment, status)

            # Stage 3: Rebooting
            await self._stage_rebooting(deployment, status)

            # Stage 4: Final status
            if will_succeed:
                await self._stage_success(deployment, status)
            else:
                error_msg = random.choice(self.config.error_messages)
                await self._stage_failure(deployment, status, error_msg)

        except Exception as e:
            logger.error(f"Deployment error: {e}")
            await self._stage_failure(deployment, status, str(e))

        finally:
            self._current_deployment = None
            self.device.current_status = DeviceStatus.IDLE
            await self.db.update_device_status(self.device.device_id, DeviceStatus.IDLE)

    async def _stage_downloading(
        self, deployment: Deployment, status: DeploymentStatus
    ) -> None:
        """Simulate downloading stage."""
        logger.info(
            f"Device {self.device.device_id} - DOWNLOADING {deployment.artifact_name}"
        )

        await self.deployments_client.update_deployment_status(
            self.device.auth_token, deployment.id, DeploymentState.DOWNLOADING
        )

        # Calculate download time based on virtual bandwidth
        download_time = self.profile.calculate_download_time(deployment.artifact_size)
        download_time = max(download_time, 2.0)  # Minimum 2 seconds

        # Simulate progress updates
        steps = 10
        for i in range(steps):
            progress = int((i + 1) / steps * 100)
            status.progress = progress
            status.status = "downloading"
            await self.db.save_deployment_status(status)

            logger.debug(f"Device {self.device.device_id} downloading: {progress}%")

            await asyncio.sleep(download_time / steps)

    async def _stage_installing(
        self, deployment: Deployment, status: DeploymentStatus
    ) -> None:
        """Simulate installing stage."""
        logger.info(
            f"Device {self.device.device_id} - INSTALLING {deployment.artifact_name}"
        )

        await self.deployments_client.update_deployment_status(
            self.device.auth_token, deployment.id, DeploymentState.INSTALLING
        )

        status.status = "installing"
        await self.db.save_deployment_status(status)

        # Simulate installation time (5-15 seconds)
        install_time = random.uniform(5, 15)
        await asyncio.sleep(install_time)

    async def _stage_rebooting(
        self, deployment: Deployment, status: DeploymentStatus
    ) -> None:
        """Simulate rebooting stage."""
        logger.info(f"Device {self.device.device_id} - REBOOTING")

        await self.deployments_client.update_deployment_status(
            self.device.auth_token, deployment.id, DeploymentState.REBOOTING
        )

        status.status = "rebooting"
        await self.db.save_deployment_status(status)

        # Simulate reboot time (3-8 seconds)
        reboot_time = random.uniform(3, 8)
        await asyncio.sleep(reboot_time)

    async def _stage_success(
        self, deployment: Deployment, status: DeploymentStatus
    ) -> None:
        """Handle successful deployment."""
        logger.info(
            f"Device {self.device.device_id} - SUCCESS - "
            f"Updated to {deployment.artifact_name}"
        )

        await self.deployments_client.update_deployment_status(
            self.device.auth_token, deployment.id, DeploymentState.SUCCESS
        )

        status.status = "success"
        status.completed_at = datetime.utcnow()
        await self.db.save_deployment_status(status)

        # Update device artifact name and rootfs-image.version
        # deployment.artifact_name already has full name (e.g., tcu-4g-lte-v1.1.0)
        self.device.inventory_data["artifact_name"] = deployment.artifact_name
        self.device.inventory_data["rootfs-image.version"] = deployment.artifact_name
        await self.db.save_device(self.device)

        # Send updated inventory immediately so Mender shows "Current software"
        await self.inventory_client.update_inventory(
            self.device.auth_token, self.device.inventory_data
        )
        logger.info(
            f"Device {self.device.device_id} - Inventory updated with new artifact_name"
        )
        # Note: No logs sent on success, only on failure

    async def _stage_failure(
        self, deployment: Deployment, status: DeploymentStatus, error_message: str
    ) -> None:
        """Handle failed deployment."""
        logger.warning(f"Device {self.device.device_id} - FAILURE - {error_message}")

        await self.deployments_client.update_deployment_status(
            self.device.auth_token,
            deployment.id,
            DeploymentState.FAILURE,
            substate=error_message[:128],  # Limit substate length
        )

        status.status = "failure"
        status.completed_at = datetime.utcnow()
        status.error_message = error_message
        await self.db.save_deployment_status(status)

        # Send failure logs
        logs = self._generate_failure_logs(deployment, error_message)
        await self.deployments_client.send_deployment_logs(
            self.device.auth_token, deployment.id, logs
        )

    def _generate_failure_logs(
        self, deployment: Deployment, error_message: str
    ) -> List[Dict[str, Any]]:
        """Generate realistic failure logs."""
        now = datetime.utcnow().isoformat() + "Z"  # RFC3339 format required by Mender
        return [
            {
                "timestamp": now,
                "level": "info",
                "message": f"Starting update to {deployment.artifact_name}",
            },
            {"timestamp": now, "level": "info", "message": "Artifact downloaded"},
            {
                "timestamp": now,
                "level": "warning",
                "message": "Potential issue detected during installation",
            },
            {
                "timestamp": now,
                "level": "error",
                "message": f"Update failed: {error_message}",
            },
            {
                "timestamp": now,
                "level": "info",
                "message": "Initiating rollback to previous version",
            },
            {
                "timestamp": now,
                "level": "info",
                "message": "Rollback completed, system stable",
            },
        ]
