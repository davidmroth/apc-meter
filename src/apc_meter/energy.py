"""Builds this meter's energy history, cost and stats service."""

from __future__ import annotations

from typing import Callable, Mapping

from energy_cost.domain import WattReading
from energy_cost.live import RecordingListener
from energy_cost.service import EnergyService
from energy_cost.settings import EnergySettings, MeterIdentity
from apc_meter.load import ESTIMATED
from apc_meter.poller import Sample

APC_IDENTITY = MeterIdentity(meter="apc", measures="pc", reports_estimates=True)


def build_energy_service(environ: Mapping[str, str], clock: Callable[[], float]) -> EnergyService:
    return EnergyService.build(EnergySettings.from_env(environ), APC_IDENTITY, clock)


def to_watt_reading(sample: Sample) -> WattReading | None:
    """The PC's wall watts from one poll, or None when the UPS gave no watts."""
    reading = sample.reading
    if reading is None or reading.load_watts is None:
        return None
    return WattReading(
        observed_at=reading.observed_at,
        watts=reading.load_watts,
        estimated=reading.load_source == ESTIMATED,
    )


def energy_listener(energy: EnergyService) -> RecordingListener[Sample]:
    return RecordingListener(energy.recorder, to_watt_reading)
