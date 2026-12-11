"""SMART1500LCD (USB 09ae:2012) HID feature-report map and decoding.

Probed on live hardware. ActivePower (0x47) is raw watts — NUT 2.8.1 wrongly
applies 1e-7 (see networkupstools/nut#3580). Voltages are tenths of a volt.
"""

from __future__ import annotations

from dataclasses import dataclass

VENDOR_ID = 0x09AE
PRODUCT_ID = 0x2012
MANUFACTURER = "Tripp Lite"
MODEL = "SMART1500LCD"
# Nameplate real power from the Tripp Lite product sheet (VA nominal is 1500).
REALPOWER_NOMINAL_WATTS = 900.0

REPORT_APPARENT_NOMINAL_VA = 0x03
REPORT_BATTERY_NOMINAL_V = 0x04
REPORT_INPUT_VOLTAGE = 0x18
REPORT_OUTPUT_VOLTAGE = 0x1B
REPORT_LOAD_PERCENT = 0x1E
REPORT_BATTERY_VOLTAGE = 0x20
REPORT_BATTERY_PERCENT = 0x34
REPORT_RUNTIME_SECONDS = 0x35
REPORT_ACTIVE_POWER = 0x47
# Interrupt IN endpoint — required keep-alive traffic for a stable USB claim.
INTERRUPT_ENDPOINT = 0x81

# Feature reports this reader fetches each poll.
POLLED_REPORT_IDS = (
    REPORT_APPARENT_NOMINAL_VA,
    REPORT_BATTERY_NOMINAL_V,
    REPORT_INPUT_VOLTAGE,
    REPORT_OUTPUT_VOLTAGE,
    REPORT_LOAD_PERCENT,
    REPORT_BATTERY_VOLTAGE,
    REPORT_BATTERY_PERCENT,
    REPORT_RUNTIME_SECONDS,
    REPORT_ACTIVE_POWER,
)


@dataclass(frozen=True)
class Smart1500LcdSnapshot:
    """Decoded values from one poll of the SMART1500LCD HID interface."""

    load_watts: float | None
    load_percent: float | None
    battery_percent: float | None
    runtime_seconds: int | None
    input_voltage: float | None
    output_voltage: float | None
    battery_voltage: float | None
    battery_voltage_nominal: float | None
    apparent_power_nominal_va: float | None


def feature_payload(report_id: int, data: bytes) -> bytes:
    """Strip a leading report-id byte when the stack echoes it."""
    if data and data[0] == report_id:
        return data[1:]
    return data


def u8(payload: bytes) -> int | None:
    if not payload:
        return None
    return payload[0]


def u16_le(payload: bytes) -> int | None:
    if len(payload) < 2:
        return None
    return payload[0] | (payload[1] << 8)


def tenths_of_unit(raw: int | None) -> float | None:
    if raw is None:
        return None
    return raw / 10.0


def decode_smart1500lcd_reports(reports: dict[int, bytes]) -> Smart1500LcdSnapshot:
    """Decode a map of report-id → raw GET_REPORT bytes into a snapshot."""

    def payload(report_id: int) -> bytes:
        raw = reports.get(report_id)
        if raw is None:
            return b""
        return feature_payload(report_id, raw)

    return Smart1500LcdSnapshot(
        load_watts=_as_float(u16_le(payload(REPORT_ACTIVE_POWER))),
        load_percent=_as_float(u8(payload(REPORT_LOAD_PERCENT))),
        battery_percent=_as_float(u8(payload(REPORT_BATTERY_PERCENT))),
        runtime_seconds=u16_le(payload(REPORT_RUNTIME_SECONDS)),
        input_voltage=tenths_of_unit(u16_le(payload(REPORT_INPUT_VOLTAGE))),
        output_voltage=tenths_of_unit(u16_le(payload(REPORT_OUTPUT_VOLTAGE))),
        battery_voltage=tenths_of_unit(u16_le(payload(REPORT_BATTERY_VOLTAGE))),
        battery_voltage_nominal=_as_float(u16_le(payload(REPORT_BATTERY_NOMINAL_V))),
        apparent_power_nominal_va=_as_float(u16_le(payload(REPORT_APPARENT_NOMINAL_VA))),
    )


def _as_float(value: int | None) -> float | None:
    if value is None:
        return None
    return float(value)


def looks_like_zero_load_glitch(snapshot: Smart1500LcdSnapshot) -> bool:
    """True when ActivePower collapsed to zero while the UPS still looks alive.

    Seen live on SMART1500LCD after claim/re-enumerate: watts (and sometimes load %)
    briefly read 0 while battery/voltage stay valid. Also treat 0 W with a non-zero
    load % as inconsistent HID data.
    """
    watts = snapshot.load_watts
    percent = snapshot.load_percent
    zero_watts = watts is None or watts <= 0
    if not zero_watts:
        return False
    if percent is not None and percent > 0:
        return True
    battery_ok = snapshot.battery_percent is not None and snapshot.battery_percent > 0
    voltage_ok = (
        (snapshot.input_voltage is not None and snapshot.input_voltage > 50)
        or (snapshot.output_voltage is not None and snapshot.output_voltage > 50)
        or (snapshot.battery_voltage is not None and snapshot.battery_voltage > 5)
    )
    return battery_ok or voltage_ok
