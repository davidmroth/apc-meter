"""In-process dummy UPS reader — no NUT, no USB."""

from __future__ import annotations

from typing import Callable

from apc_meter.domain import ONLINE, UpsIdentity, UpsReading
from apc_meter.load import DEVICE


class DummyUpsReader:
    """Returns a stable online reading for tests and dummy mode."""

    def __init__(self, clock: Callable[[], float]) -> None:
        self._clock = clock

    def read(self) -> UpsReading:
        return UpsReading(
            observed_at=self._clock(),
            identity=UpsIdentity(manufacturer="Dummy", model="UPS"),
            status_tokens=frozenset({ONLINE}),
            battery_percent=100.0,
            runtime_seconds=3600,
            load_percent=10.0,
            load_watts=90.0,
            input_voltage=120.0,
            output_voltage=120.0,
            battery_voltage=24.0,
            temperature_c=None,
            load_source=DEVICE,
            device_load_percent=10.0,
            realpower_nominal=900.0,
            battery_voltage_nominal=24.0,
        )
