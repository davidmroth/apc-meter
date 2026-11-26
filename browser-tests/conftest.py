from __future__ import annotations

import time
from collections import deque

import pytest

from energy_cost_browser_testing import MeterUnderTest
from apc_meter.energy import build_energy_service
from apc_meter.poller import ReadingPoller
from apc_meter.web import create_app

pytest_plugins = ["energy_cost_browser_testing.plugin"]

POLL_INTERVAL_SECONDS = 5.0


class NoHardwareReader:
    def read(self):
        raise AssertionError("browser tests feed readings directly and must not poll the UPS")


def _build_app(energy):
    poller = ReadingPoller(
        reader=NoHardwareReader(),
        clock=time.time,
        history=deque(maxlen=60),
        interval_sec=POLL_INTERVAL_SECONDS,
        sleeper=lambda _s: None,
    )
    return create_app(poller, energy)


@pytest.fixture
def meter_under_test() -> MeterUnderTest:
    return MeterUnderTest(
        name="apc",
        build_energy=lambda environ: build_energy_service(environ, time.time),
        build_app=_build_app,
        reports_estimates=True,
    )
