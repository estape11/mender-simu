#!/bin/bash
#
# Create Orchestrator demo material (component artifacts + manifests) for the
# system profiles of the simulator (see docs/orchestrator-simulation.md).
#
# Requires: mender-artifact and scripts/mender-orchestrator-manifest-gen
# (vendored from mendersoftware/mender-orchestrator-support).
#
# Usage:
#   $0 <profile> [output_dir]
#
# Profiles: system-core grid-site ev-platform ev-charging-hub
#           uas-lidar uas-radar uas-eo ugv-light ugv-logistics
#           atec (= the five ATEC demo profiles, see docs/demo-atec-plan.md)
#           alpha-ds alpha-cqb
#           dd (= the two Drone Dominance profiles, see docs/demo-drone-dominance.md)
#           leo-bus-v2 (LEO constellation, see docs/orchestrator-simulation.md 5e)
#           cmv22 mh60r mq25 (NAVAIR demo, see docs/demo-navair.md)
#           navair (= the three NAVAIR platforms)
#
# VERSIONS="v1 v2 v2.1" selects the manifest/component versions generated
# (default "v1 v2"; Test-Fix-Test demos want a broken v2 and a fixed v2.1).
#
# FIX_SCOPE="gnss-ins c2-link" restricts every version after the first to
# those component types: the other components keep the first version's
# artifact, so later manifests only change the listed components and the
# Orchestrator reports the rest as already installed (Drone Dominance:
# a vendor fix touches the nav and the C2 link, not the whole drone).
#
# To upload, set MENDER_URL (default https://hosted.mender.io) and TOKEN (a
# PAT of the target tenant). Component artifacts go to the classic artifacts
# API; manifests MUST go to the manifests API (v1 since GA 1.0.0; the classic
# artifacts endpoint rejects the mender-orchestrator-manifest type).
# To replace a manifest, delete it first with
#   DELETE $MENDER_URL/api/management/v1/deployments/manifests?name=<name>
# (deleting it through the artifacts endpoint leaves it listed and the new
# upload gets 409 "software with same name already exists").

set -e
cd "$(dirname "$0")/.."

PROFILE="${1:-}"
OUTPUT_DIR="${2:-./artifacts/orchestrator}"
GEN=scripts/mender-orchestrator-manifest-gen
MENDER_URL="${MENDER_URL:-https://hosted.mender.io}"
VERSIONS="${VERSIONS:-v1 v2}"
FIX_SCOPE="${FIX_SCOPE:-}"
ALL_PROFILES="system-core grid-site ev-platform ev-charging-hub uas-lidar uas-radar uas-eo ugv-light ugv-logistics alpha-ds alpha-cqb leo-bus-v2 cmv22 mh60r mq25"
ATEC_PROFILES="uas-lidar uas-radar uas-eo ugv-light ugv-logistics"
DD_PROFILES="alpha-ds alpha-cqb"
NAVAIR_PROFILES="cmv22 mh60r mq25"

usage() {
    echo "Usage: $0 <profile|atec> [output_dir]"
    echo "Profiles: $ALL_PROFILES"
    echo "  atec = $ATEC_PROFILES"
    echo "  dd   = $DD_PROFILES"
    echo "  navair = $NAVAIR_PROFILES"
    echo "Env: VERSIONS=\"v1 v2 v2.1\" (default \"$VERSIONS\"), TOKEN=<PAT> to upload"
    echo "     FIX_SCOPE=\"gnss-ins c2-link\" (versions after the first only touch these)"
    exit 1
}

# "atec" fans out to the five demo profiles, one run each
if [ "$PROFILE" = "atec" ]; then
    for p in $ATEC_PROFILES; do
        "$0" "$p" "$OUTPUT_DIR"
    done
    exit 0
fi
if [ "$PROFILE" = "dd" ]; then
    for p in $DD_PROFILES; do
        "$0" "$p" "$OUTPUT_DIR"
    done
    exit 0
fi
if [ "$PROFILE" = "navair" ]; then
    for p in $NAVAIR_PROFILES; do
        "$0" "$p" "$OUTPUT_DIR"
    done
    exit 0
fi

# Profile definitions: system_type, manifest name prefix and components as
# "component_type:version_prefix:order" triplets.
case "$PROFILE" in
    system-core)
        SYSTEM_TYPE="system-core"
        COMPONENTS="gateway:gateway:10 rtos:rtos:20"
        ;;
    grid-site)
        SYSTEM_TYPE="grid-monitoring-site"
        COMPONENTS="edge-gateway:gridgw:10 line-sensor:lsensor-fw:20 weather-station:wx-fw:30"
        ;;
    ev-platform)
        SYSTEM_TYPE="ev-platform"
        COMPONENTS="vcu:vcu-os:10 bms:bms-fw:20 inverter:inv-fw:30 adas:adas-fw:40"
        ;;
    ev-charging-hub)
        SYSTEM_TYPE="ev-charging-hub"
        COMPONENTS="site-controller:hubctl:10 charge-point:cp-fw:20 power-cabinet:pwr-fw:30"
        ;;
    # ATEC demo: three drone types (payload differs) and two UGV kits
    uas-lidar|uas-radar|uas-eo)
        SYSTEM_TYPE="$PROFILE"
        case "$PROFILE" in
            uas-lidar) PAYLOAD="lidar-payload:uas-lidar-fw:60" ;;
            uas-radar) PAYLOAD="radar-payload:uas-radar-fw:60" ;;
            uas-eo)    PAYLOAD="eo-ir-payload:uas-eoir-fw:60" ;;
        esac
        COMPONENTS="mission-computer:mc-os:10 flight-controller:fc-fw:20 esc:esc-fw:25 gnss-ins:nav-fw:30 datalink-radio:dl-fw:40 battery-mgmt:bms-fw:50 $PAYLOAD kinetic-system:kin-fw:70"
        ;;
    ugv-light)
        SYSTEM_TYPE="ugv-light"
        COMPONENTS="autonomy-compute:ec-os:10 autonomy-stack:autodrive:20 drive-by-wire:dbw-fw:30 lidar:ugv-lidar-fw:40 radar-4d:ugv-radar-fw:41 eo-ir:ugv-eoir-fw:42 comms-module:vektor:50 c2-agent:terralink:60 uas-launcher:launcher-fw:70"
        ;;
    ugv-logistics)
        SYSTEM_TYPE="ugv-logistics"
        COMPONENTS="autonomy-compute:ec-os:10 autonomy-stack:autodrive:20 drive-by-wire:dbw-fw:30 lidar:ugv-lidar-fw:40 radar-4d:ugv-radar-fw:41 comms-module:vektor:50 mesh-radio:mesh-fw:51 c2-agent:terralink:60"
        ;;
    # Aerospace: LEO spacecraft bus. Radio and power first (never lose the
    # link), attitude/propulsion next, payload, and the OBC (the host running
    # the orchestrator, Buildroot) last.
    leo-bus-v2)
        SYSTEM_TYPE="leo-bus-v2"
        COMPONENTS="sband-transceiver:sband-fw:10 eps-power-unit:eps-fw:20 adcs-controller:adcs-rtos:30 star-tracker:str-fw:31 propulsion-controller:prop-fw:32 xband-payload-sdr:sdr-fpga:40 obc-host:os:50"
        ;;
    # Drone Dominance demo: one consumable FPV-class drone per mission area
    # (A = Deep Strike, B = CQB) from vendor "alpha"; manifest name carries
    # the vendor (each vendor ships its own firmware), system_type the mission
    alpha-ds|alpha-cqb)
        case "$PROFILE" in
            alpha-ds)  SYSTEM_TYPE="dd-deep-strike" ;;
            alpha-cqb) SYSTEM_TYPE="dd-cqb" ;;
        esac
        COMPONENTS="autonomy-compute:ac-os:10 flight-controller:fc-fw:20 esc:esc-fw:25 gnss-ins:nav-fw:30 c2-link:link-fw:40 video-link:vtx-fw:50 target-recognition:atr-model:55 battery-mgmt:bms-fw:60 payload-interface:pi-fw:70"
        ;;
    # NAVAIR demo: fielded aircraft as Systems. Datalink first (never lose
    # the maintenance link), then the LRUs on 1553 / ARINC-429, the mission
    # computer (host, rootfs A/B) last. The datalink terminal is common to
    # the three platforms (same artifact in the three manifests).
    cmv22)
        SYSTEM_TYPE="cmv-22b"
        COMPONENTS="datalink-terminal:dlt-fw:10 comm-nav-radio:cnr-fw:20 flight-control-computer:fcc-sw:30 cockpit-display-unit:cdu-fw:40 health-monitoring-unit:hums-fw:50 mission-computer:mc-os:60"
        ;;
    mh60r)
        SYSTEM_TYPE="mh-60r"
        COMPONENTS="datalink-terminal:dlt-fw:10 radar-processor:radar-sw:20 acoustic-processor:acoustic-sw:30 esm-receiver:esm-fw:40 eo-ir-turret:flir-fw:41 cockpit-display-unit:cdu-fw:50 mission-processor:mp-os:60"
        ;;
    mq25)
        SYSTEM_TYPE="mq-25a"
        COMPONENTS="datalink-terminal:dlt-fw:10 satcom-terminal:satcom-fw:11 flight-control-computer:fcc-sw:20 nav-gps-ins:nav-fw:30 refueling-store-controller:ars-fw:40 vehicle-management-computer:vmc-os:50"
        ;;
    *) usage ;;
esac

command -v mender-artifact >/dev/null || {
    echo "Error: mender-artifact not found (brew install mender-artifact)"
    exit 1
}

mkdir -p "$OUTPUT_DIR"
echo "Creating Orchestrator material for $PROFILE in $OUTPUT_DIR (versions: $VERSIONS)"
[ -n "$FIX_SCOPE" ] && echo "  fix scope (versions after the first): $FIX_SCOPE"
BASE_VERSION="${VERSIONS%% *}"

# Version an artifact of component type $1 carries in manifest version $2:
# $2 itself, unless FIX_SCOPE is set and does not list the type (then the
# component stays at the first version)
component_version() {
    local ctype="$1" v="$2" scoped
    [ -z "$FIX_SCOPE" ] && { echo "$v"; return; }
    [ "$v" = "$BASE_VERSION" ] && { echo "$v"; return; }
    for scoped in $FIX_SCOPE; do
        [ "$scoped" = "$ctype" ] && { echo "$v"; return; }
    done
    echo "$BASE_VERSION"
}

# Files produced by THIS run (the upload step only touches these, so
# profiles sharing an output dir don't re-upload each other's material)
GENERATED=""

## ---- Component artifacts (module-image, empty payload) ---------------------
EMPTY_PAYLOAD=$(mktemp)
for v in $VERSIONS; do
    for spec in $COMPONENTS; do
        CTYPE="${spec%%:*}"
        rest="${spec#*:}"
        PREFIX="${rest%%:*}"
        [ "$(component_version "$CTYPE" "$v")" = "$v" ] || continue
        NAME="$PREFIX-$v"
        mender-artifact write module-image \
            --type "${CTYPE}-interface" \
            --compatible-types "$CTYPE" \
            --file "$EMPTY_PAYLOAD" \
            --output-path "$OUTPUT_DIR/$NAME.mender" \
            --artifact-name "$NAME" 2>/dev/null
        GENERATED="$GENERATED $OUTPUT_DIR/$NAME.mender"
        echo "  component artifact: $NAME.mender ($CTYPE)"
    done
done
rm -f "$EMPTY_PAYLOAD"

## ---- Manifests --------------------------------------------------------------
# NOTE: no --artifact-name — the server requires the Artifact name to EQUAL
# the manifest's `name`; manifest-gen uses the manifest name when omitted.
for v in $VERSIONS; do
    MANIFEST_NAME="$PROFILE-$v"
    YAML="$OUTPUT_DIR/$MANIFEST_NAME.yaml"
    {
        echo 'api_version: "mender/v1"'
        echo 'kind: "manifest"'
        echo "name: \"$MANIFEST_NAME\""
        echo "system_types_compatible: [\"$SYSTEM_TYPE\"]"
        echo "component_types:"
        for spec in $COMPONENTS; do
            CTYPE="${spec%%:*}"
            rest="${spec#*:}"
            PREFIX="${rest%%:*}"
            ORDER="${rest#*:}"
            echo "  $CTYPE:"
            echo "    artifact_name: $PREFIX-$(component_version "$CTYPE" "$v")"
            echo "    update_strategy: { order: $ORDER }"
        done
    } > "$YAML"
    "$GEN" --output-path "$OUTPUT_DIR/$MANIFEST_NAME.mender" \
        --system-type "$SYSTEM_TYPE" "$YAML" > /dev/null
    GENERATED="$GENERATED $OUTPUT_DIR/$MANIFEST_NAME.mender"
    echo "  manifest: $MANIFEST_NAME.mender"
done

## ---- Optional upload ---------------------------------------------------------
if [ -z "$TOKEN" ]; then
    echo ""
    echo "TOKEN not set: skipping upload. To upload, run with:"
    echo "  TOKEN=<PAT> $0 $PROFILE $OUTPUT_DIR"
    exit 0
fi

echo ""
echo "Uploading to $MENDER_URL ..."
for f in $GENERATED; do
    name=$(basename "$f" .mender)
    size=$(stat -f%z "$f" 2>/dev/null || stat -c%s "$f")
    case "$name" in
        "$PROFILE"-v*)  # manifests -> v1alpha1 API
            endpoint="$MENDER_URL/api/management/v1/deployments/manifests"
            ;;
        *)              # component artifacts -> classic API
            endpoint="$MENDER_URL/api/management/v1/deployments/artifacts"
            ;;
    esac
    code=$(curl -s -o /tmp/orch-upload.txt -w "%{http_code}" -X POST "$endpoint" \
        -H "Authorization: Bearer $TOKEN" \
        -F "size=$size" \
        -F "artifact=@$f;type=application/octet-stream")
    echo "  $name -> HTTP $code"
    [ "$code" = "201" ] || [ "$code" = "409" ] || cat /tmp/orch-upload.txt
done
