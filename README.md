# apc-meter

USB APC UPS monitor in the same shape as [psu-meter](https://github.com/davidmroth/psu-meter): a small Docker service, a live page, and a JSON feed.

psu-meter talks HID to a Corsair PSU. This service talks to an APC UPS over USB through [Network UPS Tools](https://networkupstools.org/) (`usbhid-ups` + `upsd`) and maps those variables into a domain reading. It does not scrape `upsc` text.

## What it shows

- Online / on-battery / charging / low-battery status
- Battery percent, device remaining runtime, elapsed time on battery, and remaining time calculated from the observed discharge rate
- Load percent and watts when the UPS reports them
- Input / output / battery voltage
- Inlet transfer reason and sensitivity
- A short history chart
- Safe controls the UPS actually supports: beeper mute/enable/disable and self-tests

This Back-UPS switches back to mains by itself when inlet voltage is in range. There is no NUT command to force that transfer. `load.off` and shutdown commands are intentionally not exposed.

Pages:

- `/` live UI
- `/data` current reading plus recent samples as JSON
- `POST /command` `{"name":"beeper.mute"}` — allowlisted instant commands only

Default UI port: `5001` (psu-meter already uses `5000`).

## Run on ai.local

The UPS USB cable must be on the GPU host. From this repo:

```bash
docker compose up -d --build
```

Then open `http://ai.local:5001`.

USB access uses the same `/dev/bus/usb` passthrough as psu-meter. If the driver cannot open the device, run the container privileged or add a `udev` rule for vendor `051d`.

## Dummy mode

No UPS required:

```bash
APC_METER_MODE=dummy docker compose up -d --build
```

That uses NUT `dummy-ups` with `nut/dummy.dev`.

## Tests

```bash
./scripts/test.sh
```

Tests cover status mapping, the NUT line protocol, reader discovery, poller error handling, allowlisted instant commands, and the `/`, `/data`, and `/command` contract.

## ai-platform

Same pattern as psu-meter: keep this repo standalone, then add it as `services/apc-meter` under the `monitoring` compose profile when you are ready to pin a submodule.
