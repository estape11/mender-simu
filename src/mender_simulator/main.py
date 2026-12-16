"""
Mender Fleet Simulator - Main Orchestration Script

This script orchestrates multiple simulated Mender devices using asyncio
for efficient concurrent operation.
"""

import asyncio
import glob
import signal
import sys
import logging
import argparse
from datetime import datetime, timedelta
from typing import List, Optional
from pathlib import Path

from . import __version__
from .db.database import DatabaseManager
from .db.models import Device
from .utils.config import load_config, get_enabled_industries, Config
from .utils.crypto import generate_rsa_keypair
from .simulation.profiles import IndustryProfile
from .simulation.device_simulator import DeviceSimulator
from .simulation.system_simulator import SystemDeviceSimulator
from .simulation.connect_session import DEFAULT_MAX_DEVICES
from .client.auth import AuthClient
from .client.inventory import InventoryClient
from .client.preauth import PreauthClient


# Configure logging
def setup_logging(log_file: str, log_level: str) -> None:
    """Configure logging for the simulator.

    Log files are saved per day as ``simulator_YYYY-MM-DD.log`` (derived from
    the configured *log_file* base path).  Only the last 10 days of logs are
    kept to avoid filling disk space.
    """
    level = getattr(logging, log_level.upper(), logging.INFO)

    # Build date-stamped log path from the configured base name
    log_path = Path(log_file)
    today = datetime.now().strftime("%Y-%m-%d")
    daily_log = log_path.parent / f"{log_path.stem}_{today}{log_path.suffix}"

    # Create formatters
    file_formatter = logging.Formatter(
        "%(asctime)s - %(name)s - %(levelname)s - %(message)s"
    )
    console_formatter = logging.Formatter("%(asctime)s - %(levelname)s - %(message)s")

    # File handler (daily log)
    file_handler = logging.FileHandler(daily_log)
    file_handler.setLevel(level)
    file_handler.setFormatter(file_formatter)

    # Console handler
    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setLevel(level)
    console_handler.setFormatter(console_formatter)

    # Root logger
    root_logger = logging.getLogger()
    root_logger.setLevel(level)
    root_logger.addHandler(file_handler)
    root_logger.addHandler(console_handler)

    # Remove log files older than 10 days
    _cleanup_old_logs(log_path, max_days=10)


def _cleanup_old_logs(log_path: Path, max_days: int = 10) -> None:
    """Delete daily log files older than *max_days*."""
    pattern = str(log_path.parent / f"{log_path.stem}_*{log_path.suffix}")
    cutoff = datetime.now() - timedelta(days=max_days)

    for filepath in glob.glob(pattern):
        name = Path(filepath).stem  # e.g. "simulator_2026-04-10"
        # Extract the date suffix after the last underscore
        parts = name.rsplit("_", 1)
        if len(parts) != 2:
            continue
        try:
            file_date = datetime.strptime(parts[1], "%Y-%m-%d")
        except ValueError:
            continue
        if file_date < cutoff:
            Path(filepath).unlink()
            logging.getLogger(__name__).debug(f"Removed old log: {filepath}")


logger = logging.getLogger(__name__)


def _device_index(device_id: str) -> int:
    """Extract the numeric index embedded in a device_id.

    Device ids are built as ``{prefix}-{profile}-{index:06d}`` (see
    ``_create_devices``), so the index is the trailing numeric segment. Used
    to keep component generation and new-device numbering aligned with each
    device's real index rather than its position in a list.
    """
    tail = device_id.rsplit("-", 1)[-1]
    try:
        return int(tail)
    except ValueError:
        return 0


class FleetOrchestrator:
    """Orchestrates the fleet of simulated devices."""

    def __init__(self, config: Config):
        self.config = config
        self.db: Optional[DatabaseManager] = None
        self.simulators: List[DeviceSimulator] = []
        self.tasks: List[asyncio.Task] = []
        self._shutdown_event = asyncio.Event()
        self._shutting_down = False

    async def start(self) -> None:
        """Initialize and start all device simulators."""
        logger.info("=" * 60)
        logger.info("Mender Fleet Simulator Starting")
        logger.info("=" * 60)

        # Initialize database
        self.db = DatabaseManager(self.config.simulator.database_path)
        await self.db.connect()

        # Load or create devices
        await self._initialize_devices()

        self._apply_connect_cap()

        # Start all simulators
        logger.info(f"Starting {len(self.simulators)} device simulators...")
        for simulator in self.simulators:
            task = asyncio.create_task(simulator.start())
            self.tasks.append(task)
            await asyncio.sleep(0)  # yield so each task reaches its first I/O await

        # Wait for shutdown signal
        await self._shutdown_event.wait()

    def _apply_connect_cap(self) -> None:
        """Keep at most ``addons.troubleshoot.max_devices`` websockets open."""
        addon = self.config.simulator.addons.troubleshoot
        if not addon.enabled:
            return
        cap = int(addon.options.get("max_devices", DEFAULT_MAX_DEVICES))
        enabled = [s for s in self.simulators if s.connect_enabled]
        for simulator in enabled[cap:]:
            simulator.connect_enabled = False
        logger.info(
            f"Troubleshoot add-on: mender-connect on {min(len(enabled), cap)} "
            f"of {len(enabled)} eligible devices (max_devices={cap})"
        )

    async def stop(self) -> None:
        """Gracefully stop all simulators."""
        logger.info("Initiating graceful shutdown...")

        # Stop all simulators
        for simulator in self.simulators:
            await simulator.stop()

        # Cancel all tasks
        for task in self.tasks:
            task.cancel()

        # Wait for tasks to complete
        if self.tasks:
            await asyncio.gather(*self.tasks, return_exceptions=True)

        # Close database
        if self.db:
            await self.db.close()

        logger.info("Shutdown complete")
        self._shutdown_event.set()

    def signal_shutdown(self) -> None:
        """Signal the orchestrator to shut down (idempotent)."""
        if self._shutting_down:
            return
        self._shutting_down = True
        asyncio.create_task(self.stop())

    def signal_force_poll(self) -> None:
        """Signal all devices to perform an immediate poll cycle."""
        logger.info("=" * 40)
        logger.info("SIGUSR1 received - Forcing immediate poll for all devices")
        logger.info("=" * 40)
        for simulator in self.simulators:
            simulator.force_poll()

    async def _initialize_devices(self) -> None:
        """Load existing devices or create new ones based on config."""
        enabled_industries = get_enabled_industries(self.config)

        if not enabled_industries:
            logger.warning("No industries enabled in configuration")
            return

        logger.info(f"Enabled industries: {list(enabled_industries.keys())}")

        for industry_name, industry_config in enabled_industries.items():
            profile = IndustryProfile(industry_config)

            # Check existing devices for this industry
            existing = await self.db.get_devices_by_industry(industry_name)
            existing_count = len(existing)
            target_count = industry_config.count

            logger.info(
                f"Industry '{industry_name}': {existing_count} existing, "
                f"{target_count} configured"
            )

            # Keep only target_count devices active; mark the rest for decommission
            active_devices = existing[:target_count]
            excess_devices = existing[target_count:]

            simulator_cls = (
                SystemDeviceSimulator
                if industry_config.tier == "system"
                else DeviceSimulator
            )

            for device in active_devices:
                device.inventory_data.pop("decommission", None)
                # Backfill components for devices persisted before the industry
                # became tier: system (or before this feature existed). Use the
                # device's own index (embedded in its device_id), NOT its
                # position in the list — otherwise component ids desync from the
                # device identity when the list is sparse/reordered.
                if industry_config.tier == "system" and not device.components_data:
                    device.components_data = profile.generate_components(
                        _device_index(device.device_id)
                    )
                    logger.info(
                        f"Device {device.device_id}: backfilled "
                        f"{len(device.components_data)} components"
                    )
                await self.db.save_device(device)
                simulator = simulator_cls(device, profile, self.config, self.db)
                self.simulators.append(simulator)

            if excess_devices:
                logger.info(
                    f"Industry '{industry_name}': decommissioning "
                    f"{len(excess_devices)} excess devices"
                )
                await self._decommission_excess_devices(excess_devices)

            # Create new devices if needed. Number them from the highest
            # existing index + 1 (NOT existing_count) so that after churn
            # (decommission then grow) a new device can never reuse a
            # surviving device's id and overwrite it via INSERT OR REPLACE.
            if existing_count < target_count:
                next_index = (
                    max(
                        (_device_index(d.device_id) for d in active_devices), default=-1
                    )
                    + 1
                )
                new_devices = await self._create_devices(
                    profile, target_count - existing_count, next_index
                )
                for device in new_devices:
                    simulator = simulator_cls(device, profile, self.config, self.db)
                    self.simulators.append(simulator)

        # Preauthorize devices for industries that have preauth enabled
        pat = self.config.server.personal_access_token
        if pat:
            simulators_to_preauth = [
                s
                for s in self.simulators
                if self.config.industries.get(s.device.industry_profile) is not None
                and self.config.industries[s.device.industry_profile].preauth
            ]
            if simulators_to_preauth:
                await self._preauthorize_all_devices(pat, simulators_to_preauth)

        # Summary
        counts = await self.db.count_devices_by_industry()
        total = sum(counts.values())
        logger.info(f"Total devices initialized: {total}")
        for industry, count in counts.items():
            logger.info(f"  - {industry}: {count} devices")

    async def _decommission_excess_devices(self, devices: List[Device]) -> None:
        """Send final inventory with decommission=true, then delete from DB.

        Each excess device authenticates, sends its inventory one last time
        with ``decommission: true``, and is then removed from the database.
        """
        auth_client = AuthClient(
            self.config.server.url,
            self.config.server.tenant_token,
        )
        inv_client = InventoryClient(self.config.server.url)

        try:
            for device in devices:
                # Authenticate (with the industry tier: a system-tier auth set
                # only matches auth requests that declare the same tier)
                industry_cfg = self.config.industries.get(device.industry_profile)
                token = await auth_client.authenticate(
                    device.identity_data,
                    device.rsa_public_key,
                    device.rsa_private_key,
                    tier=industry_cfg.tier if industry_cfg else "standard",
                )
                if not token:
                    logger.warning(
                        f"Device {device.device_id} could not authenticate "
                        "for final inventory — deleting from DB anyway"
                    )
                    await self.db.delete_device(device.device_id)
                    continue

                # Send inventory with decommission flag
                device.inventory_data["decommission"] = True
                sent = await inv_client.update_inventory(token, device.inventory_data)
                if sent:
                    logger.info(
                        f"Device {device.device_id} sent decommission inventory"
                    )
                else:
                    logger.warning(
                        f"Device {device.device_id} failed to send decommission "
                        "inventory — deleting from DB anyway"
                    )

                # Remove from database
                await self.db.delete_device(device.device_id)
                logger.info(f"Device {device.device_id} removed from database")
        finally:
            await auth_client.close()
            await inv_client.close()

    async def _preauthorize_all_devices(
        self, pat: str, simulators: Optional[List[DeviceSimulator]] = None
    ) -> None:
        """Preauthorize devices on the Mender server.

        Args:
            pat: Personal Access Token for the management API.
            simulators: Subset of simulators to preauthorize. Defaults to all.
        """
        targets = simulators if simulators is not None else self.simulators
        preauth_client = PreauthClient(self.config.server.url, pat)
        ok = 0
        fail = 0
        try:
            for simulator in targets:
                device = simulator.device
                success = await preauth_client.preauthorize_device(
                    device.identity_data,
                    device.rsa_public_key,
                    tier=simulator._tier,
                )
                if success:
                    ok += 1
                else:
                    fail += 1
        finally:
            await preauth_client.close()

        logger.info(f"Preauthorization complete: {ok} succeeded, {fail} failed")

    async def _create_devices(
        self, profile: IndustryProfile, count: int, start_index: int
    ) -> List[Device]:
        """Create new devices for an industry profile."""
        devices = []

        logger.info(f"Creating {count} new devices for {profile.name}")

        for i in range(count):
            index = start_index + i

            # Generate identity
            identity = profile.generate_device_identity(index)
            device_id = f"{profile.config.id_prefix}-{profile.name}-{index:06d}"

            # Generate RSA keypair
            private_key, public_key = generate_rsa_keypair()

            # Generate initial static inventory
            inventory = profile.generate_static_inventory(
                device_id, poll_interval=self.config.server.poll_interval
            )

            # System tier: instantiate the components of this system
            components = (
                profile.generate_components(index)
                if profile.config.tier == "system"
                else {}
            )

            # Create device
            device = Device(
                device_id=device_id,
                identity_data=identity,
                rsa_private_key=private_key,
                rsa_public_key=public_key,
                industry_profile=profile.name,
                current_status="idle",
                inventory_data=inventory,
                components_data=components,
            )

            # Save to database
            await self.db.save_device(device)
            devices.append(device)

            logger.debug(f"Created device: {device_id}")

        logger.info(f"Created {len(devices)} devices for {profile.name}")
        return devices


async def main(config_path: str) -> None:
    """Main entry point for the simulator."""
    # Load configuration
    try:
        config = load_config(config_path)
    except FileNotFoundError as e:
        print(f"Error: {e}")
        sys.exit(1)
    except ValueError as e:
        print(f"Configuration error: {e}")
        sys.exit(1)

    # Setup logging
    setup_logging(config.simulator.log_file, config.simulator.log_level)

    # Create orchestrator
    orchestrator = FleetOrchestrator(config)

    # Setup signal handlers
    loop = asyncio.get_event_loop()

    def handle_shutdown_signal(sig):
        logger.info(f"Received signal {sig.name}")
        orchestrator.signal_shutdown()

    def handle_force_poll_signal():
        orchestrator.signal_force_poll()

    for sig in (signal.SIGTERM, signal.SIGINT):
        loop.add_signal_handler(sig, lambda s=sig: handle_shutdown_signal(s))

    # SIGUSR1 triggers immediate poll (use: kill -USR1 <pid>)
    loop.add_signal_handler(signal.SIGUSR1, handle_force_poll_signal)

    # Run orchestrator
    try:
        await orchestrator.start()
    except Exception as e:
        logger.exception(f"Fatal error: {e}")
        await orchestrator.stop()
        sys.exit(1)


def run():
    """CLI entry point."""
    # `mender-simulator animate ...` generates a demo animation from a config
    # and a scenario (see mender_simulator.animate); everything else runs
    # the fleet.
    if len(sys.argv) > 1 and sys.argv[1] == "animate":
        from .animate.cli import main as animate_main

        sys.exit(animate_main(sys.argv[2:]))

    parser = argparse.ArgumentParser(
        description="Mender Fleet Simulator - Simulate device fleets for Mender.io"
    )
    parser.add_argument(
        "-c",
        "--config",
        default="config/config.yaml",
        help="Path to configuration file (default: config/config.yaml)",
    )
    parser.add_argument(
        "--version", action="version", version=f"Mender Fleet Simulator {__version__}"
    )

    args = parser.parse_args()

    # Run the async main
    asyncio.run(main(args.config))


if __name__ == "__main__":
    run()
