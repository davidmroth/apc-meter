# UPS Monitor

`apc-meter` is a USB APC UPS monitor in the same shape as [psu-meter](https://github.com/davidmroth/psu-meter): a small Docker service, a live page, and a JSON feed. The application name is **UPS Monitor**. The connected hardware (for example `American Power Conversion Back-UPS BE1050G3`) is the detected device, not the product title.

psu-meter talks HID to a Corsair PSU. This service talks **directly** to a Tripp Lite SMART1500LCD over USB HID (`09ae:2012`) and maps feature reports into a domain reading. It does **not** use NUT — NUT 2.8.1 TrippLite HID wrongly scales ActivePower to `0.0` ([nut#3580](https://github.com/networkupstools/nut/issues/3580)).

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

USB access uses the same `/dev/bus/usb` passthrough and `c 189:*` device cgroup rules as psu-meter. The reader detaches the kernel `usbhid` driver so it can claim the interface.

The image installs the shared `energy-cost` package, passed in as the named build context `energy-cost`. Its folder comes from `ENERGY_COST_DIR`, which defaults to `../../../energy-cost` (this repo lives in `ai-platform/services/apc-meter`; the package lives in `ai/energy-cost`). `scripts/test.sh` reads the same variable. Without compose, build with:

```bash
docker build --build-context energy-cost=../../../energy-cost -t apc-meter .
```

## Energy settings

Energy history is saved to `./data/energy.sqlite3`, so it survives restarts and rebuilds. The container clock is UTC; the web page shows times in the viewer's own time zone.

| Variable | Default | Meaning |
|---|---|---|
| `ENERGY_RATE_PER_KWH` | none | Starting price per kWh, used only until a price is saved in the page's Settings panel |
| `ENERGY_CURRENCY` | `USD` | Currency for that starting price |
| `ENERGY_DB_PATH` | `/data/energy.sqlite3` | Energy history database |
| `RAW_RETENTION_HOURS` | `48` | How long every 5-second reading is kept |
| `DETAIL_RETENTION_DAYS` | `30` | How long one-minute rows are kept |
| `HISTORY_RETENTION_DAYS` | `365` | How long UTC daily rows are kept |

## Dummy mode

No UPS required:

```bash
APC_METER_MODE=dummy docker compose up -d --build
```

That serves a fixed in-process reading (no USB, no NUT).

## Tests

```bash
./scripts/test.sh
```

Tests cover status mapping, the NUT line protocol, reader discovery, poller error handling, allowlisted instant commands, and the `/`, `/data`, and `/command` contract.

## ai-platform

Same pattern as psu-meter: keep this repo standalone, then add it as `services/apc-meter` under the `monitoring` compose profile when you are ready to pin a submodule.
