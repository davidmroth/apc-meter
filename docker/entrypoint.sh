#!/usr/bin/env bash
set -euo pipefail

MODE="${APC_METER_MODE:-usb}"
UPS_NAME="${APC_METER_UPS_NAME:-apc}"

mkdir -p /var/run/nut /var/state/ups
if id nut >/dev/null 2>&1; then
  chown nut:nut /var/run/nut /var/state/ups || true
fi

if [[ "${MODE}" == "dummy" ]]; then
  cat > /etc/nut/ups.conf <<EOF
[${UPS_NAME}]
    driver = dummy-ups
    port = /etc/nut/dummy.dev
    desc = "Dummy APC"
EOF
else
  cat > /etc/nut/ups.conf <<EOF
[${UPS_NAME}]
    driver = usbhid-ups
    port = auto
    vendorid = 051d
    desc = "APC UPS"
    pollinterval = 5
    user = root
EOF
fi

cat > /etc/nut/nut.conf <<EOF
MODE=standalone
EOF

cat > /etc/nut/upsd.conf <<EOF
LISTEN 127.0.0.1 3493
EOF

cat > /etc/nut/upsd.users <<EOF
[monuser]
    password = monpass
    upsmon slave

[controller]
    password = controllerpass
    instcmds = beeper.disable beeper.enable beeper.mute test.battery.start.quick test.battery.stop test.panel.start test.panel.stop
EOF

cp /app/nut/dummy.dev /etc/nut/dummy.dev

upsdrvctl -u root start
upsd -u root

ready=0
for _ in $(seq 1 20); do
  status="$(upsc "${UPS_NAME}@localhost" ups.status 2>/dev/null || true)"
  if [[ -n "${status}" && "${status}" != "WAIT" ]]; then
    ready=1
    break
  fi
  sleep 1
done
if [[ "${ready}" -ne 1 ]]; then
  echo "NUT did not leave WAIT before starting the web app" >&2
fi

exec python -m apc_meter.web
