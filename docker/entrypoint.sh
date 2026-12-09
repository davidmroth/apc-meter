#!/usr/bin/env bash
set -euo pipefail

# Direct USB HID (or dummy) — NUT is no longer started.
MODE="${APC_METER_MODE:-usb}"
echo "apc-meter starting mode=${MODE}"
exec python -m apc_meter.web
