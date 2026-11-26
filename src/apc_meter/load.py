from __future__ import annotations

from dataclasses import dataclass

DEVICE = "device"
WATTS = "watts"
ESTIMATED = "estimated"
INVERTER_EFFICIENCY = 0.85
KNOWN_BATTERY_AH = {
    "BE1050G3": 9.0,
}


@dataclass(frozen=True)
class LoadMeasurement:
    percent: float | None
    watts: float | None
    source: str | None
    device_percent: float | None
    nominal_watts: float | None

    def to_public_dict(self) -> dict[str, object]:
        return {
            "load_percent": self.percent,
            "load_watts": self.watts,
            "load_source": self.source,
            "device_load_percent": self.device_percent,
            "realpower_nominal": self.nominal_watts,
        }


def infer_battery_capacity_ah(model: str | None, reported_ah: float | None) -> float | None:
    if reported_ah is not None and reported_ah > 0:
        return reported_ah
    if model is None:
        return None
    for token in model.upper().replace("-", " ").split():
        capacity = KNOWN_BATTERY_AH.get(token)
        if capacity is not None:
            return capacity
    return None


def usable_battery_watt_hours(
    capacity_ah: float,
    voltage_nominal: float,
    charge_percent: float,
    *,
    efficiency: float = INVERTER_EFFICIENCY,
) -> float:
    return capacity_ah * voltage_nominal * (charge_percent / 100.0) * efficiency


def estimate_watts_from_runtime(
    watt_hours: float,
    runtime_seconds: int,
) -> float | None:
    if runtime_seconds <= 0 or watt_hours <= 0:
        return None
    return watt_hours / (runtime_seconds / 3600.0)


def percent_from_watts(watts: float, nominal_watts: float) -> float:
    return 100.0 * watts / nominal_watts


def _round_percent(value: float) -> float:
    return round(max(0.0, value), 1)


def _round_watts(value: float) -> float:
    return round(max(0.0, value), 1)


def _from_device(
    device_percent: float,
    watts: float | None,
    nominal_watts: float | None,
) -> LoadMeasurement:
    resolved_watts = watts
    if resolved_watts is None and nominal_watts is not None:
        resolved_watts = nominal_watts * device_percent / 100.0
    return LoadMeasurement(
        percent=_round_percent(device_percent),
        watts=_round_watts(resolved_watts) if resolved_watts is not None else None,
        source=DEVICE,
        device_percent=device_percent,
        nominal_watts=nominal_watts,
    )


def _from_watts(watts: float, nominal_watts: float, device_percent: float | None) -> LoadMeasurement:
    return LoadMeasurement(
        percent=_round_percent(percent_from_watts(watts, nominal_watts)),
        watts=_round_watts(watts),
        source=WATTS,
        device_percent=device_percent,
        nominal_watts=nominal_watts,
    )


def _from_runtime(
    charge_percent: float | None,
    runtime_seconds: int | None,
    capacity_ah: float | None,
    voltage_nominal: float | None,
    nominal_watts: float | None,
    device_percent: float | None,
) -> LoadMeasurement | None:
    if None in (charge_percent, runtime_seconds, capacity_ah, voltage_nominal, nominal_watts):
        return None
    if charge_percent <= 0 or runtime_seconds <= 0 or capacity_ah <= 0:
        return None
    if voltage_nominal <= 0 or nominal_watts <= 0:
        return None
    watt_hours = usable_battery_watt_hours(capacity_ah, voltage_nominal, charge_percent)
    watts = estimate_watts_from_runtime(watt_hours, runtime_seconds)
    if watts is None:
        return None
    return LoadMeasurement(
        percent=_round_percent(percent_from_watts(watts, nominal_watts)),
        watts=_round_watts(watts),
        source=ESTIMATED,
        device_percent=device_percent,
        nominal_watts=nominal_watts,
    )


def device_reports_load(device_percent: float | None) -> bool:
    return device_percent is not None and device_percent > 0


def measure_load(
    *,
    device_percent: float | None,
    watts: float | None,
    nominal_watts: float | None,
    charge_percent: float | None,
    runtime_seconds: int | None,
    capacity_ah: float | None,
    voltage_nominal: float | None,
) -> LoadMeasurement:
    if device_reports_load(device_percent):
        return _from_device(device_percent, watts, nominal_watts)
    if watts is not None and nominal_watts is not None and nominal_watts > 0:
        return _from_watts(watts, nominal_watts, device_percent)
    if watts is not None:
        return LoadMeasurement(
            percent=None,
            watts=_round_watts(watts),
            source=WATTS,
            device_percent=device_percent,
            nominal_watts=nominal_watts,
        )
    estimated = _from_runtime(
        charge_percent,
        runtime_seconds,
        capacity_ah,
        voltage_nominal,
        nominal_watts,
        device_percent,
    )
    if estimated is not None:
        return estimated
    return LoadMeasurement(
        percent=None,
        watts=None,
        source=None,
        device_percent=device_percent,
        nominal_watts=nominal_watts,
    )
