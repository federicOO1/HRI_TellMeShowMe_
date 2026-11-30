#!/usr/bin/env bash
# Configure and export Cyclone DDS settings to connect to the real TIAGo.
#
# Usage:
#   ./connect_tiago.sh -i <TIAGO_IP> -d <NET_INTERFACE> [-D <DOMAIN_ID>]
#   ./connect_tiago.sh --ip 10.68.0.1 --dev eno1
#
# Must be sourced (not just executed) so the exported vars persist in your shell:
#   source ./connect_tiago.sh -i 10.68.0.1 -d eno1

if [[ "${BASH_SOURCE[0]}" == "${0}" ]]; then
  SOURCED=0
else
  SOURCED=1
fi

if [[ "$SOURCED" -eq 0 ]]; then
  set -euo pipefail
else
  set -uo pipefail
fi

TIAGO_IP=""
NET_DEV=""
DOMAIN_ID="${ROS_DOMAIN_ID:-1}"
CONFIG_PATH="/tmp/cyclonedds_tiago.xml"

usage() {
  echo "Usage: source $0 -i <TIAGO_IP> -d <NET_INTERFACE> [-D <DOMAIN_ID>]"
  echo "  -i, --ip     TIAGo IP address (e.g. 10.68.0.1)"
  echo "  -d, --dev    Local network interface facing the TIAGo (e.g. eno1, wlo1)"
  echo "  -D, --domain ROS_DOMAIN_ID (default: ${DOMAIN_ID})"
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    -i|--ip) TIAGO_IP="$2"; shift 2 ;;
    -d|--dev) NET_DEV="$2"; shift 2 ;;
    -D|--domain) DOMAIN_ID="$2"; shift 2 ;;
    -h|--help)
      usage
      if [[ "$SOURCED" -eq 1 ]]; then return 0; else exit 0; fi
      ;;
    *)
      usage
      echo "Unknown argument: $1" >&2
      if [[ "$SOURCED" -eq 1 ]]; then return 1; else exit 1; fi
      ;;
  esac
done

if [[ -z "$TIAGO_IP" || -z "$NET_DEV" ]]; then
  usage
  echo "Error: --ip and --dev are required." >&2
  if [[ "$SOURCED" -eq 1 ]]; then return 1; else exit 1; fi
fi

AVAILABLE_DEVS="$(ls /sys/class/net 2>/dev/null)"

if [[ -z "$AVAILABLE_DEVS" ]]; then
  echo "Error: could not enumerate network interfaces (/sys/class/net not accessible)." >&2
  if [[ "$SOURCED" -eq 1 ]]; then return 1; else exit 1; fi
fi

if ! grep -qx "$NET_DEV" <<< "$AVAILABLE_DEVS"; then
  echo "Error: interface '$NET_DEV' does not exist in this container." >&2
  echo "Note: the interface name seen inside the container must match the real one" >&2
  echo "(with --net host it's the same name as the host, e.g. eno1/wlo1)." >&2
  echo "Interfaces available in this container:" >&2
  echo "$AVAILABLE_DEVS" | sed 's/^/  - /' >&2
  echo "Rerun with -d <one of the interfaces above>." >&2
  if [[ "$SOURCED" -eq 1 ]]; then return 1; else exit 1; fi
fi

echo "[connect_tiago] Generating Cyclone DDS config -> $CONFIG_PATH"
cat > "$CONFIG_PATH" <<EOF
<?xml version="1.0" encoding="UTF-8" ?>
<CycloneDDS xmlns="https://cdds.io/config" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" xsi:schemaLocation="https://cdds.io/config https://raw.githubusercontent.com/eclipse-cyclonedds/cyclonedds/master/etc/cyclonedds.xsd">
  <Domain id="any">
    <General>
      <Interfaces>
        <NetworkInterface name="${NET_DEV}" priority="default" multicast="true" />
      </Interfaces>
      <AllowMulticast>spdp</AllowMulticast>
      <DontRoute>true</DontRoute>
    </General>
    <Discovery>
      <Peers>
        <Peer address="${TIAGO_IP}" />
      </Peers>
      <ParticipantIndex>auto</ParticipantIndex>
      <MaxAutoParticipantIndex>100</MaxAutoParticipantIndex>
    </Discovery>
    <Internal>
      <Watermarks>
        <WhcHigh>500kB</WhcHigh>
      </Watermarks>
    </Internal>
  </Domain>
</CycloneDDS>
EOF

export RMW_IMPLEMENTATION="rmw_cyclonedds_cpp"
export CYCLONEDDS_URI="file://${CONFIG_PATH}"
export ROS_DOMAIN_ID="${DOMAIN_ID}"

echo "[connect_tiago] RMW_IMPLEMENTATION=${RMW_IMPLEMENTATION}"
echo "[connect_tiago] CYCLONEDDS_URI=${CYCLONEDDS_URI}"
echo "[connect_tiago] ROS_DOMAIN_ID=${ROS_DOMAIN_ID}"

echo "[connect_tiago] Checking reachability of ${TIAGO_IP}..."
if ping -c 2 -W 2 "$TIAGO_IP" &>/dev/null; then
  echo "[connect_tiago] OK: ${TIAGO_IP} is reachable."
else
  echo "[connect_tiago] WARNING: ping to ${TIAGO_IP} failed (may be normal if ICMP is blocked)."
fi

if command -v ros2 &>/dev/null; then
  echo "[connect_tiago] Restarting ros2 daemon to apply the new config..."
  ros2 daemon stop &>/dev/null || true
  ros2 daemon start &>/dev/null || true
  echo "[connect_tiago] Done. Try: ros2 topic list"
else
  echo "[connect_tiago] ros2 not found in PATH, skipping daemon restart."
fi

echo "[connect_tiago] Setup complete."
