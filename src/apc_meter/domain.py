from __future__ import annotations

from dataclasses import dataclass
from typing import Mapping

from apc_meter.load import LoadMeasurement, infer_battery_capacity_ah, measure_load

ONLINE = "OL"
ON_BATTERY = "OB"
LOW_BATTERY = "LB"
CHARGING = "CHRG"
DISCHARGING = "DISCHRG"
REPLACE_BATTERY = "RB"
OVERLOAD = "OVER"
BYPASS = "BYPASS"
CALIBRATING = "CAL"
OFF = "OFF"
FORCED_SHUTDOWN = "FSD"

_STATUS_LABELS = (
    (FORCED_SHUTDOWN, "Forced shutdown"),
    (ON_BATTERY, "On battery"),
    (LOW_BATTERY, "Low battery"),
    (OVERLOAD, "Overload"),
    (REPLACE_BATTERY, "Replace battery"),
    (BYPASS, "Bypass"),
    (CALIBRATING, "Calibrating"),
    (OFF, "Off"),
    (CHARGING, "Charging"),
    (ONLINE, "Online"),
)


@dataclass(frozen=True)
class UpsIdentity:
    manufacturer: str
    model: str
    serial: str | None = None

    def display_name(self) -> str:
        parts = [part for part in (self.manufacturer, self.model) if part]
        return " ".join(parts) if parts else "APC UPS"


@dataclass(frozen=True)
class UpsReading:
    observed_at: float
    identity: UpsIdentity
    status_tokens: frozenset[str]
    battery_percent: float | None
    runtime_seconds: int | None
    load_percent: float | None
    load_watts: float | None
    input_voltage: float | None
    output_voltage: float | None
    battery_voltage: float | None
    temperature_c: float | None
    input_transfer_reason: str | None = None
    input_transfer_low: float | None = None
    input_transfer_high: float | None = None
    input_sensitivity: str | None = None
    beeper_status: str | None = None
    test_result: str | None = None
    load_source: str | None = None
    device_load_percent: float | None = None
    realpower_nominal: float | None = None
    battery_capacity_ah: float | None = None
    battery_voltage_nominal: float | None = None

    def has_token(self, token: str) -> bool:
        return token in self.status_tokens

    def is_on_mains(self) -> bool:
        return self.has_token(ONLINE) and not self.has_token(ON_BATTERY)

    def is_on_battery(self) -> bool:
        return self.has_token(ON_BATTERY)

    def is_charging(self) -> bool:
        return self.has_token(CHARGING)

    def is_low_battery(self) -> bool:
        return self.has_token(LOW_BATTERY)

    def input_is_dead(self) -> bool:
        return self.input_voltage is not None and self.input_voltage <= 0

    def status_label(self) -> str:
        for token, label in _STATUS_LABELS:
            if self.has_token(token):
                return label
        if self.status_tokens:
            return " ".join(sorted(self.status_tokens))
        return "Unknown"

    def to_public_dict(self) -> dict[str, object]:
        return {
            "observed_at": self.observed_at,
            "manufacturer": self.identity.manufacturer,
            "model": self.identity.model,
            "serial": self.identity.serial,
            "display_name": self.identity.display_name(),
            "status": self.status_label(),
            "status_tokens": sorted(self.status_tokens),
            "on_mains": self.is_on_mains(),
            "on_battery": self.is_on_battery(),
            "charging": self.is_charging(),
            "low_battery": self.is_low_battery(),
            "battery_percent": self.battery_percent,
            "runtime_seconds": self.runtime_seconds,
            "load_percent": self.load_percent,
            "load_watts": self.load_watts,
            "load_source": self.load_source,
            "device_load_percent": self.device_load_percent,
            "realpower_nominal": self.realpower_nominal,
            "input_voltage": self.input_voltage,
            "output_voltage": self.output_voltage,
            "battery_voltage": self.battery_voltage,
            "temperature_c": self.temperature_c,
            "input_transfer_reason": self.input_transfer_reason,
            "input_transfer_low": self.input_transfer_low,
            "input_transfer_high": self.input_transfer_high,
            "input_sensitivity": self.input_sensitivity,
            "beeper_status": self.beeper_status,
            "test_result": self.test_result,
        }


def parse_status_tokens(raw: str | None) -> frozenset[str]:
    if not raw:
        return frozenset()
    return frozenset(token for token in raw.split() if token)


def first_present(values: Mapping[str, str], *keys: str) -> str | None:
    for key in keys:
        value = values.get(key)
        if value not in (None, ""):
            return value
    return None


def parse_optional_float(raw: str | None) -> float | None:
    if raw in (None, ""):
        return None
    return float(raw)


def parse_optional_int(raw: str | None) -> int | None:
    value = parse_optional_float(raw)
    if value is None:
        return None
    return int(round(value))


def _measure_load_from_nut(
    model: str,
    values: Mapping[str, str],
    battery_percent: float | None,
    runtime_seconds: int | None,
) -> tuple[LoadMeasurement, float | None, float | None, float | None, float | None]:
    device_load_percent = parse_optional_float(first_present(values, "ups.load"))
    realpower_nominal = parse_optional_float(first_present(values, "ups.realpower.nominal"))
    battery_voltage_nominal = parse_optional_float(
        first_present(values, "battery.voltage.nominal")
    )
    battery_capacity_ah = infer_battery_capacity_ah(
        model,
        parse_optional_float(first_present(values, "battery.capacity")),
    )
    load = measure_load(
        device_percent=device_load_percent,
        watts=parse_optional_float(
            first_present(values, "ups.realpower", "output.realpower", "ups.power")
        ),
        nominal_watts=realpower_nominal,
        charge_percent=battery_percent,
        runtime_seconds=runtime_seconds,
        capacity_ah=battery_capacity_ah,
        voltage_nominal=battery_voltage_nominal,
    )
    return load, device_load_percent, realpower_nominal, battery_capacity_ah, battery_voltage_nominal


def reading_from_nut_vars(observed_at: float, values: Mapping[str, str]) -> UpsReading:
    identity = UpsIdentity(
        manufacturer=first_present(values, "ups.mfr", "device.mfr") or "APC",
        model=first_present(values, "ups.model", "device.model") or "UPS",
        serial=first_present(values, "ups.serial", "device.serial"),
    )
    battery_percent = parse_optional_float(first_present(values, "battery.charge"))
    runtime_seconds = parse_optional_int(first_present(values, "battery.runtime"))
    load, device_load_percent, realpower_nominal, battery_capacity_ah, battery_voltage_nominal = (
        _measure_load_from_nut(identity.model, values, battery_percent, runtime_seconds)
    )
    return UpsReading(
        observed_at=observed_at,
        identity=identity,
        status_tokens=parse_status_tokens(first_present(values, "ups.status")),
        battery_percent=battery_percent,
        runtime_seconds=runtime_seconds,
        load_percent=load.percent,
        load_watts=load.watts,
        input_voltage=parse_optional_float(first_present(values, "input.voltage")),
        output_voltage=parse_optional_float(first_present(values, "output.voltage")),
        battery_voltage=parse_optional_float(first_present(values, "battery.voltage")),
        temperature_c=parse_optional_float(
            first_present(values, "ups.temperature", "battery.temperature")
        ),
        input_transfer_reason=first_present(values, "input.transfer.reason"),
        input_transfer_low=parse_optional_float(first_present(values, "input.transfer.low")),
        input_transfer_high=parse_optional_float(first_present(values, "input.transfer.high")),
        input_sensitivity=first_present(values, "input.sensitivity"),
        beeper_status=first_present(values, "ups.beeper.status"),
        test_result=first_present(values, "ups.test.result"),
        load_source=load.source,
        device_load_percent=device_load_percent,
        realpower_nominal=realpower_nominal,
        battery_capacity_ah=battery_capacity_ah,
        battery_voltage_nominal=battery_voltage_nominal,
    )
