from __future__ import annotations

from dataclasses import dataclass

from apc_meter.domain import UpsReading

MIN_ELAPSED_SECONDS_FOR_ESTIMATE = 60.0
MIN_CHARGE_DROP_PERCENT = 1.0


@dataclass(frozen=True)
class DischargeEstimate:
    remaining_seconds: int
    percent_per_hour: float


@dataclass(frozen=True)
class OnBatteryRuntime:
    active: bool
    started_at: float | None
    elapsed_seconds: int | None
    charge_at_start: float | None
    charge_now: float | None
    estimated_remaining_seconds: int | None
    discharge_percent_per_hour: float | None
    device_runtime_seconds: int | None

    def to_public_dict(self) -> dict[str, object]:
        return {
            "active": self.active,
            "started_at": self.started_at,
            "elapsed_seconds": self.elapsed_seconds,
            "charge_at_start": self.charge_at_start,
            "charge_now": self.charge_now,
            "estimated_remaining_seconds": self.estimated_remaining_seconds,
            "discharge_percent_per_hour": self.discharge_percent_per_hour,
            "device_runtime_seconds": self.device_runtime_seconds,
        }


def idle_on_battery_runtime(
    device_runtime_seconds: int | None = None,
) -> OnBatteryRuntime:
    return OnBatteryRuntime(
        active=False,
        started_at=None,
        elapsed_seconds=None,
        charge_at_start=None,
        charge_now=None,
        estimated_remaining_seconds=None,
        discharge_percent_per_hour=None,
        device_runtime_seconds=device_runtime_seconds,
    )


def estimate_remaining_from_discharge(
    elapsed_seconds: float,
    charge_at_start: float,
    charge_now: float,
    *,
    min_elapsed_seconds: float = MIN_ELAPSED_SECONDS_FOR_ESTIMATE,
    min_charge_drop_percent: float = MIN_CHARGE_DROP_PERCENT,
) -> DischargeEstimate | None:
    if elapsed_seconds < min_elapsed_seconds:
        return None
    drop = charge_at_start - charge_now
    if drop < min_charge_drop_percent:
        return None
    percent_per_hour = drop / elapsed_seconds * 3600.0
    if charge_now <= 0:
        return DischargeEstimate(remaining_seconds=0, percent_per_hour=percent_per_hour)
    remaining = charge_now * elapsed_seconds / drop
    return DischargeEstimate(
        remaining_seconds=int(round(remaining)),
        percent_per_hour=percent_per_hour,
    )


class OnBatteryRuntimeTracker:
    def __init__(
        self,
        *,
        min_elapsed_seconds: float = MIN_ELAPSED_SECONDS_FOR_ESTIMATE,
        min_charge_drop_percent: float = MIN_CHARGE_DROP_PERCENT,
    ) -> None:
        self._min_elapsed_seconds = min_elapsed_seconds
        self._min_charge_drop_percent = min_charge_drop_percent
        self._started_at: float | None = None
        self._charge_at_start: float | None = None
        self._last_reading: UpsReading | None = None

    def observe(self, reading: UpsReading | None) -> None:
        if reading is None:
            return
        if not reading.is_on_battery():
            self._clear()
            self._last_reading = reading
            return
        if self._started_at is None:
            self._started_at = reading.observed_at
        if self._charge_at_start is None and reading.battery_percent is not None:
            self._charge_at_start = reading.battery_percent
        self._last_reading = reading

    def snapshot(self, now: float) -> OnBatteryRuntime:
        reading = self._last_reading
        device_runtime = reading.runtime_seconds if reading else None
        if self._started_at is None or reading is None or not reading.is_on_battery():
            return idle_on_battery_runtime(device_runtime)
        elapsed = max(0.0, now - self._started_at)
        charge_now = reading.battery_percent
        estimate = None
        if self._charge_at_start is not None and charge_now is not None:
            estimate = estimate_remaining_from_discharge(
                elapsed,
                self._charge_at_start,
                charge_now,
                min_elapsed_seconds=self._min_elapsed_seconds,
                min_charge_drop_percent=self._min_charge_drop_percent,
            )
        return OnBatteryRuntime(
            active=True,
            started_at=self._started_at,
            elapsed_seconds=int(round(elapsed)),
            charge_at_start=self._charge_at_start,
            charge_now=charge_now,
            estimated_remaining_seconds=(
                estimate.remaining_seconds if estimate else None
            ),
            discharge_percent_per_hour=(
                estimate.percent_per_hour if estimate else None
            ),
            device_runtime_seconds=device_runtime,
        )

    def _clear(self) -> None:
        self._started_at = None
        self._charge_at_start = None
