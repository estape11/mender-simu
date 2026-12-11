"""Industry profiles for device identity and inventory generation."""

import random
from typing import Dict, Any, Optional
from datetime import datetime

from .. import __version__
from ..utils.config import IndustryConfig
from .geo_data import random_land_location


class IndustryProfile:
    """Generates realistic device identities and inventory for each industry."""

    def __init__(self, config: IndustryConfig):
        self.config = config
        self.name = config.name
        # Several industries may share one code profile (config `profile:`)
        self.profile_key = config.profile_key

    def generate_device_identity(self, index: int) -> Dict[str, str]:
        """
        Generate unique device identity based on industry.

        Args:
            index: Device index within this industry

        Returns:
            Identity data dictionary
        """
        generators = {
            "automotive": self._generate_automotive_identity,
            "smart_buildings": self._generate_smart_buildings_identity,
            "medical": self._generate_medical_identity,
            "industrial_iot": self._generate_industrial_identity,
            "retail": self._generate_retail_identity,
            "ev_charging": self._generate_ev_charging_identity,
            "uas_airframe": self._generate_uas_airframe_identity,
            "uas_gcs": self._generate_uas_gcs_identity,
            "system_core": self._generate_system_core_identity,
            "grid_site": self._generate_grid_site_identity,
            "ev_vehicle": self._generate_ev_vehicle_identity,
            "charging_hub": self._generate_charging_hub_identity,
            "uas_system": self._generate_uas_system_identity,
            "ugv_system": self._generate_ugv_system_identity,
            "aerospace_system": self._generate_aerospace_identity,
            "naval_aircraft": self._generate_naval_aircraft_identity,
            "navair_lab": self._generate_navair_lab_identity,
        }

        generator = generators.get(self.profile_key, self._generate_generic_identity)
        return generator(index)

    def generate_static_inventory(
        self, device_id: str, poll_interval: int = 30
    ) -> Dict[str, Any]:
        """
        Generate static inventory attributes (called once at device creation).

        Args:
            device_id: The device identifier
            poll_interval: Polling interval in seconds

        Returns:
            Static inventory data dictionary
        """
        base_inventory = dict(self.config.inventory)

        # Add common static attributes
        base_inventory["device_id"] = device_id
        base_inventory["industry"] = self.name
        base_inventory["simulator_version"] = __version__
        base_inventory["poll_interval_seconds"] = poll_interval

        # Assign a random real-world (land-based) location and a hostname,
        # matching the inventory attribute names real Mender devices report.
        base_inventory.update(random_land_location())
        base_inventory["hostname"] = f"{self.name}-{device_id[:8]}"

        # Format artifact_name as {device_type}-{version} for Mender compatibility
        version = base_inventory.get("artifact_name", "unknown")
        device_type = base_inventory.get("device_type", "unknown")
        full_artifact_name = f"{device_type}-{version}"
        base_inventory["artifact_name"] = full_artifact_name
        base_inventory["rootfs-image.version"] = full_artifact_name

        # System tier (any industry, keyed on tier, not profile name):
        # the installed manifest name goes verbatim in artifact_name and
        # rootfs-image.version comes from the system component at submit
        if self.config.tier == "system":
            self._enrich_system_static(base_inventory)

        # Add industry-specific static attributes
        enrichers = {
            "automotive": self._enrich_automotive_static,
            "smart_buildings": self._enrich_smart_buildings_static,
            "medical": self._enrich_medical_static,
            "industrial_iot": self._enrich_industrial_static,
            "retail": self._enrich_retail_static,
            "ev_charging": self._enrich_ev_charging_static,
            "uas_airframe": self._enrich_uas_airframe_static,
            "uas_gcs": self._enrich_uas_gcs_static,
            "grid_site": self._enrich_grid_site_static,
            "ev_vehicle": self._enrich_ev_vehicle_static,
            "charging_hub": self._enrich_charging_hub_static,
            "uas_system": self._enrich_uas_system_static,
            "ugv_system": self._enrich_ugv_system_static,
            "aerospace_system": self._enrich_aerospace_static,
            "naval_aircraft": self._enrich_naval_aircraft_static,
            "navair_lab": self._enrich_navair_lab_static,
        }

        enricher = enrichers.get(self.profile_key)
        if enricher:
            enricher(base_inventory)

        return base_inventory

    def update_telemetry(self, inventory: Dict[str, Any]) -> Dict[str, Any]:
        """
        Update telemetry/dynamic attributes (called on each poll).

        Args:
            inventory: Existing inventory to update

        Returns:
            Updated inventory with new telemetry values
        """
        # Update common dynamic attributes
        inventory["last_seen"] = datetime.utcnow().isoformat()

        # Add industry-specific telemetry
        updaters = {
            "automotive": self._update_automotive_telemetry,
            "smart_buildings": self._update_smart_buildings_telemetry,
            "medical": self._update_medical_telemetry,
            "industrial_iot": self._update_industrial_telemetry,
            "retail": self._update_retail_telemetry,
            "ev_charging": self._update_ev_charging_telemetry,
            "uas_airframe": self._update_uas_airframe_telemetry,
            "uas_gcs": self._update_uas_gcs_telemetry,
            "grid_site": self._update_grid_site_telemetry,
            "ev_vehicle": self._update_ev_vehicle_telemetry,
            "uas_system": self._update_uas_system_telemetry,
            "ugv_system": self._update_ugv_system_telemetry,
            "aerospace_system": self._update_aerospace_telemetry,
            "naval_aircraft": self._update_naval_aircraft_telemetry,
            "navair_lab": self._update_navair_lab_telemetry,
        }

        updater = updaters.get(self.profile_key)
        if updater:
            updater(inventory)

        return inventory

    def calculate_download_time(self, content_length_bytes: int) -> float:
        """
        Calculate simulated download time based on virtual bandwidth.

        Args:
            content_length_bytes: Size of artifact in bytes

        Returns:
            Download time in seconds
        """
        bandwidth_bytes_per_sec = self.config.bandwidth_kbps * 1024
        if bandwidth_bytes_per_sec <= 0:
            return 1.0

        base_time = content_length_bytes / bandwidth_bytes_per_sec

        # Add some jitter (±10%)
        jitter = random.uniform(0.9, 1.1)
        return base_time * jitter

    # Identity generators

    def _generate_automotive_identity(self, index: int) -> Dict[str, str]:
        """Generate VIN-based identity for automotive."""
        manufacturers = self.config.extra_config.get(
            "manufacturers", ["WVWZZZ", "3VWDP7"]
        )
        manufacturer = random.choice(manufacturers)
        year = random.choice("ABCDEFGHJKLMNPRSTVWXY")  # VIN year codes
        serial = f"{index:06d}"

        vin = f"{manufacturer}{year}{serial}"[:17].ljust(17, "0")

        return {
            "mac": self._generate_mac(),
            "vin": vin,
        }

    def _generate_smart_buildings_identity(self, index: int) -> Dict[str, str]:
        """Generate identity for smart buildings."""
        oui_prefixes = self.config.extra_config.get(
            "oui_prefixes", ["00:1A:2B", "DC:A6:32"]
        )
        oui = random.choice(oui_prefixes)
        device_part = ":".join([f"{random.randint(0, 255):02X}" for _ in range(3)])
        mac = f"{oui}:{device_part}"
        serial_number = f"BMS{index:08d}"

        return {
            "mac": mac,
            "serial_number": serial_number,
        }

    def _generate_medical_identity(self, index: int) -> Dict[str, str]:
        """Generate identity for medical devices."""
        serial_number = f"MED{index:08d}"

        return {
            "mac": self._generate_mac(),
            "serial_number": serial_number,
        }

    def _generate_industrial_identity(self, index: int) -> Dict[str, str]:
        """Generate identity for industrial IoT."""
        serial_number = f"IND{index:08d}"

        return {
            "mac": self._generate_mac(),
            "serial_number": serial_number,
        }

    def _generate_retail_identity(self, index: int) -> Dict[str, str]:
        """Generate POS terminal identity for retail."""
        pos_sn = f"POS{index:08d}"

        return {
            "mac": self._generate_mac(),
            "pos_sn": pos_sn,
        }

    def _generate_ev_charging_identity(self, index: int) -> Dict[str, str]:
        """Generate identity for EV charging stations."""
        networks = self.config.extra_config.get(
            "networks", ["NET-WEST", "NET-EAST", "NET-CENTRAL"]
        )
        network = random.choice(networks)
        station_id = f"ST{index // 4:05d}"  # 4 ports per station
        port_id = f"P{(index % 4) + 1}"
        evse_id = f"EVC-{network}-{station_id}-{port_id}"

        return {
            "mac": self._generate_mac(),
            "evse_id": evse_id,
        }

    def _generate_uas_airframe_identity(self, index: int) -> Dict[str, str]:
        """Generate tail-number identity for UAS airframes."""
        start = self.config.extra_config.get("tail_number_start", 140)
        tail_number = f"UAS-{start + index:04d}"

        return {
            "mac": self._generate_mac(),
            "tail_number": tail_number,
        }

    def _generate_uas_gcs_identity(self, index: int) -> Dict[str, str]:
        """Generate identity for ground control stations."""
        station_id = f"GCS-{index + 1:02d}"

        return {
            "mac": self._generate_mac(),
            "station_id": station_id,
        }

    def _generate_system_core_identity(self, index: int) -> Dict[str, str]:
        """Generate identity for generic Orchestrator systems."""
        return {
            "mac": self._generate_mac(),
            "system_id": f"SYS-{self._site_token(index)}",
        }

    def _generate_grid_site_identity(self, index: int) -> Dict[str, str]:
        """Generate identity for power-grid line monitoring sites."""
        return {
            "mac": self._generate_mac(),
            "site_id": f"GRID-SITE-{self._site_token(index)}",
        }

    def _generate_ev_vehicle_identity(self, index: int) -> Dict[str, str]:
        """Generate VIN-based identity for software-defined EVs."""
        manufacturers = self.config.extra_config.get("manufacturers", ["5YJEV1"])
        manufacturer = random.choice(manufacturers)
        year = random.choice("STVWXY")
        return {
            "mac": self._generate_mac(),
            "vin": f"{manufacturer}{year}{index:06d}"[:17].ljust(17, "0"),
        }

    def _generate_charging_hub_identity(self, index: int) -> Dict[str, str]:
        """Generate identity for EV charging hubs (whole-site systems)."""
        return {
            "mac": self._generate_mac(),
            "hub_id": f"HUB-{self._site_token(index)}",
        }

    def _generate_uas_system_identity(self, index: int) -> Dict[str, str]:
        """Tail-number identity for System-tier drones (ATEC demo).

        Uses the site token so component ids share the tail number
        (`site_number_start: 140`, `site_token_width: 4` -> UAS-0140).
        `id_token_prefix` overrides the prefix (Drone Dominance lots use the
        mission area: `id_token_prefix: "A"` -> A-0417).
        """
        prefix = self.config.extra_config.get("id_token_prefix", "UAS")
        return {
            "mac": self._generate_mac(),
            "tail_number": f"{prefix}-{self._site_token(index)}",
        }

    def _generate_ugv_system_identity(self, index: int) -> Dict[str, str]:
        """Vehicle-id identity for System-tier UGVs (ATEC demo)."""
        prefix = self.config.extra_config.get("id_token_prefix", "UGV")
        return {
            "mac": self._generate_mac(),
            "vehicle_id": f"{prefix}-{self._site_token(index)}",
        }

    def _generate_aerospace_identity(self, index: int) -> Dict[str, str]:
        """Spacecraft identity for System-tier satellites (LEO constellation).

        `id_token_prefix` (default SAT-LEO) + site token -> SAT-LEO-001; the
        site token (001) is what component ids are built from.
        """
        prefix = self.config.extra_config.get("id_token_prefix", "SAT-LEO")
        return {
            "mac": self._generate_mac(),
            "spacecraft_id": f"{prefix}-{self._site_token(index)}",
        }

    def _generate_naval_aircraft_identity(self, index: int) -> Dict[str, str]:
        """Bureau Number identity for System-tier naval aircraft (NAVAIR demo).

        `buno_prefix` + site token -> 169801; the site token (801) is what
        component ids are built from (`CDU-801`), so each platform gets its
        own `site_number_start` and the BuNos never collide.
        """
        prefix = self.config.extra_config.get("buno_prefix", "169")
        return {
            "mac": self._generate_mac(),
            "buno": f"{prefix}{self._site_token(index)}",
        }

    def _generate_navair_lab_identity(self, index: int) -> Dict[str, str]:
        """Asset-tag identity for lab / integration bench nodes (NAVAIR demo)."""
        prefix = self.config.extra_config.get("asset_tag_prefix", "NAWCAD")
        return {
            "mac": self._generate_mac(),
            "asset_tag": f"{prefix}-{index + 1:05d}",
        }

    def _generate_generic_identity(self, index: int) -> Dict[str, str]:
        """Generate generic device identity."""
        return {
            "mac": self._generate_mac(),
            "serial": f"DEV-{index:08d}",
        }

    # Inventory enrichers

    # Static inventory enrichers (called once at device creation)

    def _enrich_automotive_static(self, inventory: Dict[str, Any]) -> None:
        """Add static automotive attributes."""
        variants = self.config.inventory.get("oem_variant", ["standard"])
        inventory["oem_variant"] = random.choice(variants)
        # Initial odometer value (will increment in telemetry)
        inventory["odometer_km"] = random.randint(0, 200000)

    def _enrich_smart_buildings_static(self, inventory: Dict[str, Any]) -> None:
        """Add static smart building attributes."""
        zones = self.config.inventory.get("zone_types", ["hvac"])
        inventory["zone_type"] = random.choice(zones)
        inventory["floor"] = random.randint(1, 50)
        inventory["room_count"] = random.randint(1, 20)

    def _enrich_medical_static(self, inventory: Dict[str, Any]) -> None:
        """Add static medical device attributes."""
        device_classes = self.config.extra_config.get("device_classes", ["II", "III"])
        inventory["fda_device_class"] = random.choice(device_classes)
        compliance = self.config.inventory.get("compliance", ["FDA-510k"])
        inventory["compliance_standards"] = compliance
        inventory["calibration_due"] = "2025-06-15"
        inventory["software_validated"] = True

    def _enrich_industrial_static(self, inventory: Dict[str, Any]) -> None:
        """Add static industrial IoT attributes."""
        plants = self.config.extra_config.get("plants", ["PLANT-A", "PLANT-B"])
        inventory["plant_id"] = random.choice(plants)
        inventory["line"] = f"L{random.randint(1, 10):02d}"
        inventory["unit"] = f"U{random.randint(0, 99):03d}"
        protocols = self.config.inventory.get("protocols", ["modbus"])
        inventory["supported_protocols"] = protocols
        inventory["plc_connected"] = random.choice([True, False])

    def _enrich_retail_static(self, inventory: Dict[str, Any]) -> None:
        """Add static retail POS attributes."""
        regions = self.config.extra_config.get("regions", ["NA", "EU"])
        inventory["region"] = random.choice(regions)
        inventory["store_id"] = str(random.randint(1000, 9999))
        modules = self.config.inventory.get("payment_modules", ["chip"])
        inventory["payment_modules"] = modules
        inventory["receipt_printer"] = random.choice([True, False])

    def _enrich_ev_charging_static(self, inventory: Dict[str, Any]) -> None:
        """Add static EV charging station attributes."""
        charger_types = self.config.inventory.get(
            "charger_types", ["ac-level2-7kW", "dc-fast-50kW"]
        )
        inventory["charger_type"] = random.choice(charger_types)
        protocols = self.config.inventory.get("protocols", ["ocpp-2.0.1"])
        inventory["supported_protocols"] = protocols
        connectors = self.config.inventory.get("connector_types", ["ccs2", "type2"])
        inventory["connector_type"] = random.choice(connectors)
        inventory["max_power_kw"] = random.choice([3, 7, 11, 22, 50, 150])
        inventory["location_type"] = random.choice(
            ["highway", "urban", "shopping-center", "workplace", "residential"]
        )
        inventory["sessions_total"] = random.randint(0, 50000)

    def _enrich_uas_airframe_static(self, inventory: Dict[str, Any]) -> None:
        """Add static UAS airframe attributes (OTA UAS fleet demo)."""
        # Mixed-version fleet: each airframe boots a different flight-os
        # release, so a group-targeted deployment has real work to do.
        os_name = self.config.extra_config.get("os_name", "flight-os")
        versions = self.config.extra_config.get("os_versions", ["2.1", "2.2", "2.3"])
        artifact = f"{os_name}-{random.choice(versions)}"
        inventory["artifact_name"] = artifact
        inventory["rootfs-image.version"] = artifact
        # A/B dual-rootfs layout with an encrypted data partition.
        inventory["update_scheme"] = "dual-rootfs-ab"
        inventory["active_partition"] = random.choice(["A", "B"])
        inventory["data_partition"] = "luks-encrypted-key-sealed-in-tpm"
        # Identity key held in hardware; only signed artifacts are installed.
        inventory["tpm_version"] = "2.0"
        inventory["identity_key_storage"] = "tpm"
        inventory["artifact_verification"] = "signed-only"
        # System composition: one aircraft, per-component versions and buses.
        inventory["flight_controller_version"] = random.choice(["4.1", "4.2"])
        inventory["gnss_receiver_version"] = "2.0"
        inventory["eo_ir_payload_version"] = random.choice(["1.7", "1.8"])
        inventory["battery_mgmt_version"] = random.choice(["6.0", "6.1"])
        inventory["mission_computer_version"] = random.choice(["3.1", "3.2"])
        inventory["component_buses"] = ["can", "uart", "ethernet", "smbus"]
        # Where the airframe operates and the link it polls over (outbound
        # HTTPS only; the environment determines the link type).
        environment, link = random.choice(
            [
                ("depot-maintenance", "wired-lan"),
                ("forward-deployed", "tactical-lte"),
                ("remote-outpost", "satcom"),
            ]
        )
        inventory["network_environment"] = environment
        inventory["link_type"] = link
        # Remotely managed configuration (Configure add-on).
        inventory["telemetry_rate_hz"] = 10
        inventory["geofence_profile"] = "training"
        inventory["datalink_channel"] = 4
        inventory["log_level"] = "info"
        inventory["flight_hours"] = random.randint(50, 1200)

    def _enrich_uas_gcs_static(self, inventory: Dict[str, Any]) -> None:
        """Add static ground control station attributes."""
        os_name = self.config.extra_config.get("os_name", "gcs-os")
        versions = self.config.extra_config.get("os_versions", ["4.8", "4.9", "5.0"])
        artifact = f"{os_name}-{random.choice(versions)}"
        inventory["artifact_name"] = artifact
        inventory["rootfs-image.version"] = artifact
        inventory["station_role"] = random.choice(["primary", "backup"])
        inventory["operator_seats"] = random.choice([1, 2])
        inventory["link_type"] = "wired-lan"

    def _enrich_system_static(self, inventory: Dict[str, Any]) -> None:
        """Static attributes for generic Orchestrator systems.

        System devices report the installed manifest name verbatim as
        artifact_name (no {device_type}-{version} formatting) and do not use
        rootfs-image.version.
        """
        inventory["artifact_name"] = self.config.inventory.get(
            "artifact_name", "unknown"
        )
        inventory.pop("rootfs-image.version", None)

    def _enrich_grid_site_static(self, inventory: Dict[str, Any]) -> None:
        """Static attributes for power-grid line monitoring sites."""
        lines = self.config.extra_config.get(
            "line_ids", ["TL-115kV-North", "TL-230kV-East"]
        )
        inventory["line_id"] = random.choice(lines)
        inventory["span_id"] = f"SPAN-{random.randint(1, 60):03d}"
        inventory["backhaul"] = random.choice(["lte", "lte", "satellite"])

    def _enrich_ev_vehicle_static(self, inventory: Dict[str, Any]) -> None:
        """Static attributes for software-defined EV systems."""
        platforms = self.config.extra_config.get("platform_revs", ["rev-b", "rev-c"])
        inventory["platform_rev"] = random.choice(platforms)
        inventory["odometer_km"] = random.randint(0, 120000)
        inventory["battery_soh_pct"] = random.randint(88, 100)

    def _enrich_charging_hub_static(self, inventory: Dict[str, Any]) -> None:
        """Static attributes for EV charging hub systems."""
        inventory["location_type"] = random.choice(
            ["highway", "urban", "workplace", "fleet-depot"]
        )
        inventory["grid_connection_kw"] = random.choice([150, 300, 600])

    def _enrich_uas_system_static(self, inventory: Dict[str, Any]) -> None:
        """Static attributes for System-tier drones (ATEC demo).

        The installed manifest is the artifact_name (set by the system
        enricher); this adds the airframe security posture, the payload
        class of this drone type and its operating environment.
        """
        extra = self.config.extra_config
        inventory["payload_class"] = extra.get("payload_class", "multi-sensor")
        inventory["airframe"] = extra.get("airframe", "quad-x")
        inventory["update_scheme"] = "dual-rootfs-ab"
        inventory["tpm_version"] = "2.0"
        inventory["identity_key_storage"] = "tpm"
        inventory["artifact_verification"] = "signed-only"
        environment, link = random.choice(
            [
                ("depot-maintenance", "wired-lan"),
                ("forward-deployed", "tactical-lte"),
                ("remote-outpost", "satcom"),
            ]
        )
        inventory["network_environment"] = environment
        inventory["link_type"] = link
        inventory["flight_hours"] = random.randint(50, 1200)
        inventory["mission_status"] = "mission-ready"

    def _enrich_ugv_system_static(self, inventory: Dict[str, Any]) -> None:
        """Static attributes for System-tier UGVs with a modular autonomy kit."""
        extra = self.config.extra_config
        inventory["base_platform"] = extra.get("base_platform", "unspecified")
        inventory["autonomy_kit"] = extra.get("autonomy_kit", "modular-kit")
        inventory["comms_profile"] = random.choice(
            extra.get("comms_profiles", ["mesh", "lte", "satcom"])
        )
        if extra.get("convoy", False):
            inventory["convoy_role"] = random.choice(["leader", "follower", "follower"])
        inventory["identity_key_storage"] = "tpm"
        inventory["artifact_verification"] = "signed-only"
        inventory["odometer_km"] = random.randint(100, 20000)
        inventory["mission_status"] = "mission-ready"

    def _enrich_aerospace_static(self, inventory: Dict[str, Any]) -> None:
        """Static attributes for LEO spacecraft (System tier).

        Models a heterogeneous constellation: hardware revision and orbit
        plane (dynamic groups in the demo: update only the rev-b sats), the
        ground gateway that proxies the spacecraft to the server, and the
        constrained, signed-only update path of a Buildroot OBC.
        """
        extra = self.config.extra_config
        inventory["os_build"] = extra.get("os_build", "buildroot-2026.02")
        inventory["hw_revision"] = random.choice(
            extra.get("hw_revisions", ["rev-b", "rev-c"])
        )
        inventory["orbit_plane"] = random.choice(
            extra.get("orbit_planes", ["SSO-500km", "LEO-550km-INC45"])
        )
        inventory["gateway_node"] = random.choice(
            extra.get("gateway_nodes", ["GS-NORTH-01", "GS-SOUTH-02"])
        )
        inventory["transport_layer"] = extra.get(
            "transport_layer", "proprietary-rf-api"
        )
        inventory["comms_mode"] = "gateway-proxy"
        inventory["update_scheme"] = "dual-rootfs-ab"
        inventory["artifact_verification"] = "signed-only"
        inventory["identity_key_storage"] = "secure-element"
        inventory["orbit_passes_total"] = random.randint(500, 9000)
        inventory["mission_status"] = "mission-ready"

    def _enrich_naval_aircraft_static(self, inventory: Dict[str, Any]) -> None:
        """Static attributes for fielded naval aircraft (System tier).

        One platform per industry (CMV-22B, MH-60R, MQ-25A); the squadron,
        home station and avionics block segment the fleet for dynamic
        groups (update one squadron first). The installed manifest (the
        aircraft's OFP release) is the artifact_name.
        """
        extra = self.config.extra_config
        inventory["platform"] = extra.get("platform", "aircraft")
        inventory["squadron"] = random.choice(extra.get("squadrons", ["VX-23"]))
        inventory["home_station"] = random.choice(
            extra.get("home_stations", ["NAS Patuxent River"])
        )
        inventory["avionics_block"] = random.choice(
            extra.get("avionics_blocks", ["blk-1", "blk-2"])
        )
        inventory["maintenance_level"] = "O-level"
        inventory["update_scheme"] = "dual-rootfs-ab"
        inventory["artifact_verification"] = "signed-only"
        inventory["identity_key_storage"] = "tpm"
        environment, link = random.choice(
            [
                ("flight-line", "wired-lan"),
                ("hangar", "wired-lan"),
                ("embarked", "shipboard-lan"),
            ]
        )
        inventory["network_environment"] = environment
        inventory["link_type"] = link
        inventory["flight_hours"] = random.randint(200, 4000)
        inventory["mission_status"] = "mission-ready"

    def _enrich_navair_lab_static(self, inventory: Dict[str, Any]) -> None:
        """Static attributes for engineering-lab and systems-integration
        bench nodes: site, lab, bench and the program under test, so the
        same baseline can be rolled out site by site."""
        extra = self.config.extra_config
        inventory["site"] = random.choice(extra.get("sites", ["NAS Patuxent River"]))
        inventory["lab"] = random.choice(extra.get("labs", ["SIL"]))
        inventory["program"] = random.choice(extra.get("programs", ["CMV-22B"]))
        inventory["bench_role"] = random.choice(
            extra.get("bench_roles", ["sil-node", "hil-rig", "data-logger"])
        )
        inventory["os_build"] = extra.get("os_build", "navair-linux-2026.11")
        inventory["config_baseline"] = extra.get("config_baseline", "lab-baseline-26.1")
        inventory["update_scheme"] = "dual-rootfs-ab"
        inventory["artifact_verification"] = "signed-only"
        inventory["link_type"] = "wired-lan"
        inventory["bench_status"] = "available"

    # Dynamic attribute updaters (called on each poll)
    # Note: Mender is NOT a real-time telemetry system. These are device
    # status attributes that change infrequently, not sensor readings.

    def _update_automotive_telemetry(self, inventory: Dict[str, Any]) -> None:
        """Update automotive status attributes."""
        # Odometer only increments slowly (device status, not real-time)
        current_km = inventory.get("odometer_km", 0)
        inventory["odometer_km"] = current_km + random.randint(0, 10)

    def _update_smart_buildings_telemetry(self, inventory: Dict[str, Any]) -> None:
        """Update smart building status attributes."""
        # HVAC mode changes infrequently
        if random.random() < 0.1:  # 10% chance to change
            inventory["hvac_mode"] = random.choice(
                ["cooling", "heating", "idle", "auto"]
            )

    def _update_medical_telemetry(self, inventory: Dict[str, Any]) -> None:
        """Update medical device status attributes."""
        # Device operational status, not patient data
        pass  # Medical devices report static inventory only

    def _update_industrial_telemetry(self, inventory: Dict[str, Any]) -> None:
        """Update industrial IoT status attributes."""
        # Uptime increments (hours since last boot)
        current_uptime = inventory.get("uptime_hours", 0)
        inventory["uptime_hours"] = current_uptime + round(random.uniform(0.5, 1), 2)

    def _update_retail_telemetry(self, inventory: Dict[str, Any]) -> None:
        """Update retail POS status attributes."""
        # Device operational status only
        pass  # POS terminals report static inventory only

    def _update_ev_charging_telemetry(self, inventory: Dict[str, Any]) -> None:
        """Update EV charging station status attributes."""
        # Charging session counter increments slowly
        current_sessions = inventory.get("sessions_total", 0)
        if random.random() < 0.3:  # 30% chance of a new session since last poll
            inventory["sessions_total"] = current_sessions + 1
        # Charger availability status
        inventory["charger_status"] = random.choice(
            ["available", "charging", "available", "available", "faulted"]
        )

    def _update_uas_airframe_telemetry(self, inventory: Dict[str, Any]) -> None:
        """Update UAS airframe status attributes."""
        # Flight hours accumulate slowly between check-ins.
        current_hours = inventory.get("flight_hours", 0)
        inventory["flight_hours"] = round(current_hours + random.uniform(0, 0.5), 1)
        # Tactical and SATCOM links degrade now and then; wired stays nominal.
        if inventory.get("link_type") != "wired-lan" and random.random() < 0.15:
            inventory["link_status"] = "degraded"
        else:
            inventory["link_status"] = "nominal"

    def _update_uas_gcs_telemetry(self, inventory: Dict[str, Any]) -> None:
        """Update ground control station status attributes."""
        pass  # Ground stations report static inventory only

    def _update_ev_vehicle_telemetry(self, inventory: Dict[str, Any]) -> None:
        """Update vehicle-level status attributes (non-realtime)."""
        inventory["odometer_km"] = inventory.get("odometer_km", 0) + random.randint(
            0, 15
        )
        # Battery state of health degrades very rarely
        if random.random() < 0.01:
            inventory["battery_soh_pct"] = max(
                70, inventory.get("battery_soh_pct", 100) - 1
            )

    def _update_grid_site_telemetry(self, inventory: Dict[str, Any]) -> None:
        """Update site-level grid monitoring status attributes.

        Mender inventory is not a real-time telemetry channel: these model
        slow-changing device status (hourly DLR rating, link quality class,
        battery health), initialized once and refreshed only occasionally.
        """
        if "ampacity_rating_a" not in inventory:
            inventory["ampacity_rating_a"] = random.randint(800, 1600)
            inventory["backhaul_rssi_dbm"] = random.randint(-110, -70)
            inventory["battery_health"] = "good"
            return
        # DLR rating is recomputed upstream about once an hour
        if random.random() < 0.1:
            inventory["ampacity_rating_a"] = random.randint(800, 1600)
        # Link quality drifts slowly
        if random.random() < 0.1:
            rssi = inventory.get("backhaul_rssi_dbm", -90)
            inventory["backhaul_rssi_dbm"] = max(
                -115, min(-65, rssi + random.randint(-4, 4))
            )
        # Battery health degrades rarely
        if random.random() < 0.02:
            inventory["battery_health"] = random.choice(["good", "good", "degraded"])

    def _update_uas_system_telemetry(self, inventory: Dict[str, Any]) -> None:
        """Drone-level status (non-realtime): flight hours and link class."""
        hours = inventory.get("flight_hours", 0)
        inventory["flight_hours"] = round(hours + random.uniform(0, 0.5), 1)
        if inventory.get("link_type") != "wired-lan" and random.random() < 0.15:
            inventory["link_status"] = "degraded"
        else:
            inventory["link_status"] = "nominal"

    def _update_ugv_system_telemetry(self, inventory: Dict[str, Any]) -> None:
        """UGV-level status (non-realtime): odometer and link class."""
        inventory["odometer_km"] = inventory.get("odometer_km", 0) + random.randint(
            0, 10
        )
        if inventory.get("comms_profile") != "mesh" and random.random() < 0.1:
            inventory["link_status"] = "degraded"
        else:
            inventory["link_status"] = "nominal"

    def _update_aerospace_telemetry(self, inventory: Dict[str, Any]) -> None:
        """Spacecraft status between contact windows: passes and link class."""
        inventory["orbit_passes_total"] = inventory.get(
            "orbit_passes_total", 0
        ) + random.randint(0, 2)
        inventory["link_status"] = "degraded" if random.random() < 0.1 else "nominal"
        inventory["last_contact_gs"] = inventory.get("gateway_node", "GS-NORTH-01")

    def _update_naval_aircraft_telemetry(self, inventory: Dict[str, Any]) -> None:
        """Aircraft status between sorties: hours flown and the maintenance link."""
        inventory["flight_hours"] = inventory.get("flight_hours", 0) + random.randint(
            0, 2
        )
        inventory["link_status"] = "degraded" if random.random() < 0.05 else "nominal"

    def _update_navair_lab_telemetry(self, inventory: Dict[str, Any]) -> None:
        """Bench occupancy changes between test campaigns, not per poll."""
        if random.random() < 0.05:
            inventory["bench_status"] = random.choice(
                ["available", "available", "in-test", "maintenance"]
            )

    # System tier: components

    def generate_components(self, index: int) -> Dict[str, Dict[str, Any]]:
        """Instantiate the components of one system from config.

        Each entry in config.components describes a component type:
        component_type, id_format (placeholders {site_id}, {tail} as an
        alias, {n}), count and initial_version, plus optional static attrs.
        """
        site_id = self._site_token(index)
        components: Dict[str, Dict[str, Any]] = {}
        # Exactly one component is the "system component" (the host running
        # the orchestrator, rootfs-image interface). Orchestrator >= 1.0.0
        # reports it in inventory and the GA server requires it; defaults to
        # the first component spec when none is marked in the config.
        specs = self.config.components
        has_marked = any(s.get("system_component") for s in specs)
        for i, spec in enumerate(specs):
            count = spec.get("count", 1)
            is_system = spec.get("system_component", i == 0 and not has_marked)
            for n in range(1, count + 1):
                comp_id = spec.get("id_format", "C-{site_id}-{n}").format(
                    site_id=site_id, tail=site_id, n=n
                )
                components[comp_id] = {
                    "component_type": spec.get("component_type", "component"),
                    "version": spec.get("initial_version", "v1"),
                    **spec.get("attrs", {}),
                }
                if is_system and n == 1:
                    components[comp_id]["system_component"] = "true"
        return components

    def update_component_telemetry(
        self, components_data: Dict[str, Dict[str, Any]]
    ) -> None:
        """Update per-component status attributes (called on each poll).

        Non-realtime by design (Mender inventory is not a telemetry channel):
        values model slowly-changing aggregates (e.g. the last hourly reading
        a sensor reported), set once and drifted occasionally, plus a health
        status per component.
        """
        updaters = {
            "grid_site": self._update_grid_site_components,
            "ev_vehicle": self._update_ev_vehicle_components,
            "charging_hub": self._update_charging_hub_components,
            "uas_system": self._update_uas_system_components,
            "ugv_system": self._update_ugv_system_components,
            "aerospace_system": self._update_aerospace_components,
            "naval_aircraft": self._update_naval_aircraft_components,
        }
        updater = updaters.get(self.profile_key)
        if updater:
            updater(components_data)

    def component_failure_reason(
        self, component_id: str, component: Dict[str, Any]
    ) -> Optional[str]:
        """Extra detail for the orchestrator log when a component does not
        commit; None keeps the generic log lines.

        Avionics profiles name the subsystem and its bus, as a real interface
        script would (e.g. "ADCS-004: checksum mismatch on CAN bus",
        "CDU-804: post-load BIT failed on MIL-STD-1553 bus").
        """
        bus = str(component.get("bus", "data"))
        if self.profile_key == "aerospace_system":
            return f"{component_id}: checksum mismatch on {bus.upper()} bus"
        if self.profile_key == "naval_aircraft":
            label = {"1553": "MIL-STD-1553", "arinc-429": "ARINC-429"}.get(
                bus, bus.capitalize()
            )
            return f"{component_id}: post-load BIT failed on {label} bus"
        return None

    def _update_grid_site_components(
        self, components_data: Dict[str, Dict[str, Any]]
    ) -> None:
        for comp in components_data.values():
            if comp.get("component_type") != "line-sensor":
                continue
            if "conductor_temp_c" not in comp:
                comp["conductor_temp_c"] = round(random.uniform(25.0, 85.0), 1)
                comp["sag_m"] = round(random.uniform(6.0, 11.0), 2)
                comp["sensor_status"] = "ok"
                continue
            # Hourly aggregates drift a little between check-ins
            if random.random() < 0.15:
                temp = comp["conductor_temp_c"] + random.uniform(-3.0, 3.0)
                comp["conductor_temp_c"] = round(max(15.0, min(95.0, temp)), 1)
                sag = comp["sag_m"] + random.uniform(-0.2, 0.2)
                comp["sag_m"] = round(max(5.0, min(12.0, sag)), 2)
            if random.random() < 0.02:
                comp["sensor_status"] = random.choice(["ok", "ok", "needs-calibration"])

    def _update_ev_vehicle_components(
        self, components_data: Dict[str, Dict[str, Any]]
    ) -> None:
        for comp in components_data.values():
            ctype = comp.get("component_type")
            if ctype == "bms":
                if "cell_delta_mv" not in comp:
                    comp["cell_delta_mv"] = random.randint(5, 25)
                    comp["bms_status"] = "balanced"
                elif random.random() < 0.05:
                    comp["cell_delta_mv"] = max(
                        3, comp["cell_delta_mv"] + random.randint(-3, 3)
                    )
            elif ctype == "inverter":
                if "thermal_derate_events" not in comp:
                    comp["thermal_derate_events"] = 0
                elif random.random() < 0.03:
                    comp["thermal_derate_events"] += 1

    def _update_charging_hub_components(
        self, components_data: Dict[str, Dict[str, Any]]
    ) -> None:
        for comp in components_data.values():
            if comp.get("component_type") != "charge-point":
                continue
            if "sessions_total" not in comp:
                comp["sessions_total"] = random.randint(0, 8000)
                comp["connector_status"] = "available"
                continue
            # A couple of charging sessions between check-ins at most
            if random.random() < 0.3:
                comp["sessions_total"] += 1
            if random.random() < 0.1:
                comp["connector_status"] = random.choice(
                    ["available", "charging", "available", "faulted"]
                )

    def _update_uas_system_components(
        self, components_data: Dict[str, Dict[str, Any]]
    ) -> None:
        """Per-component status for drones: payload health, battery cycles."""
        for comp_id, comp in components_data.items():
            self._ensure_serial(comp_id, comp)
            ctype = comp.get("component_type", "")
            if ctype.endswith("-payload"):
                if "payload_status" not in comp:
                    comp["payload_status"] = "ok"
                elif random.random() < 0.02:
                    comp["payload_status"] = random.choice(
                        ["ok", "ok", "needs-calibration"]
                    )
            elif ctype == "battery-mgmt":
                if "cycle_count" not in comp:
                    comp["cycle_count"] = random.randint(20, 400)
                elif random.random() < 0.2:
                    comp["cycle_count"] += 1

    def _update_ugv_system_components(
        self, components_data: Dict[str, Dict[str, Any]]
    ) -> None:
        """Per-component status for UGV kits: link quality, calibration."""
        for comp_id, comp in components_data.items():
            self._ensure_serial(comp_id, comp)
            ctype = comp.get("component_type", "")
            if ctype in ("comms-module", "mesh-radio"):
                if "link_quality" not in comp:
                    comp["link_quality"] = "nominal"
                elif random.random() < 0.1:
                    comp["link_quality"] = random.choice(
                        ["nominal", "nominal", "degraded"]
                    )
            elif ctype in ("lidar", "radar-4d", "eo-ir"):
                if "calibration_status" not in comp:
                    comp["calibration_status"] = "ok"
                elif random.random() < 0.02:
                    comp["calibration_status"] = random.choice(
                        ["ok", "ok", "needs-calibration"]
                    )

    def _update_aerospace_components(
        self, components_data: Dict[str, Dict[str, Any]]
    ) -> None:
        """Per-subsystem status for spacecraft: power budget, pointing mode,
        propellant, sensor calibration and radio link quality."""
        for comp_id, comp in components_data.items():
            self._ensure_serial(comp_id, comp)
            ctype = comp.get("component_type", "")
            if ctype == "eps-power-unit":
                if "battery_soc_pct" not in comp:
                    comp["battery_soc_pct"] = random.randint(70, 100)
                elif random.random() < 0.3:
                    soc = comp["battery_soc_pct"] + random.randint(-5, 5)
                    comp["battery_soc_pct"] = max(40, min(100, soc))
            elif ctype == "adcs-controller":
                if "pointing_mode" not in comp:
                    comp["pointing_mode"] = "nadir"
                elif random.random() < 0.02:
                    comp["pointing_mode"] = random.choice(
                        ["nadir", "nadir", "sun-safe"]
                    )
            elif ctype == "propulsion-controller":
                if "propellant_pct" not in comp:
                    comp["propellant_pct"] = random.randint(60, 100)
                elif random.random() < 0.05:
                    comp["propellant_pct"] = max(0, comp["propellant_pct"] - 1)
            elif ctype in ("star-tracker", "xband-payload-sdr"):
                if "calibration_status" not in comp:
                    comp["calibration_status"] = "ok"
                elif random.random() < 0.02:
                    comp["calibration_status"] = random.choice(
                        ["ok", "ok", "needs-calibration"]
                    )
            elif ctype == "sband-transceiver":
                if "link_quality" not in comp:
                    comp["link_quality"] = "nominal"
                elif random.random() < 0.1:
                    comp["link_quality"] = random.choice(
                        ["nominal", "nominal", "degraded"]
                    )

    def _update_naval_aircraft_components(
        self, components_data: Dict[str, Dict[str, Any]]
    ) -> None:
        """Per-LRU status for naval aircraft: built-in test result on every
        line-replaceable unit and link quality on the datalinks."""
        for comp_id, comp in components_data.items():
            self._ensure_serial(comp_id, comp)
            if "bit_status" not in comp:
                comp["bit_status"] = "pass"
            elif random.random() < 0.02:
                comp["bit_status"] = random.choice(["pass", "pass", "degraded"])
            ctype = comp.get("component_type", "")
            if "datalink" in ctype or "satcom" in ctype:
                if "link_quality" not in comp:
                    comp["link_quality"] = "nominal"
                elif random.random() < 0.1:
                    comp["link_quality"] = random.choice(
                        ["nominal", "nominal", "degraded"]
                    )

    @staticmethod
    def _ensure_serial(comp_id: str, comp: Dict[str, Any]) -> None:
        """Assign a stable per-component serial number once."""
        if "serial_number" not in comp:
            comp["serial_number"] = f"SN-{comp_id}-{random.randint(1000, 9999)}"

    def _site_token(self, index: int) -> str:
        """Per-system site token used by identities and component ids."""
        start = self.config.extra_config.get("site_number_start", 1)
        default_width = 4 if self.profile_key == "grid_site" else 3
        width = self.config.extra_config.get("site_token_width", default_width)
        return f"{start + index:0{width}d}"

    # Helpers

    def _generate_mac(self) -> str:
        """Generate random MAC address."""
        return ":".join([f"{random.randint(0, 255):02X}" for _ in range(6)])

    def get_success_probability(self) -> float:
        """Get success probability for updates based on industry."""
        # Medical devices should have higher success rate (more stable)
        if self.name == "medical":
            return 0.95
        # Industrial devices may have more failures due to harsh environments
        if self.name == "industrial_iot":
            return 0.75
        # EV chargers in outdoor/public locations are prone to connectivity issues
        if self.name == "ev_charging":
            return 0.78
        # Default
        return 0.80
