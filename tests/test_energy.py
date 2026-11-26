from collections import deque

from energy_cost.domain import WattReading
from energy_cost.timeutil import UtcRange
from apc_meter.energy import build_energy_service, energy_listener, to_watt_reading
from apc_meter.exceptions import UpsReadError
from apc_meter.load import DEVICE, ESTIMATED, WATTS
from apc_meter.poller import ReadingPoller, Sample
from test_poller import FakeReader, sample_reading

# 2026-10-13T00:00:00Z
HOUR_START = 1_791_849_600.0
IN_MEMORY_ENERGY_ENV = {"ENERGY_DB_PATH": ":memory:", "ENERGY_RATE_PER_KWH": "0.15"}


def sample_with(**overrides) -> Sample:
    reading = sample_reading(observed_at=HOUR_START, **overrides)
    return Sample(observed_at=reading.observed_at, reading=reading, error=None)


def test_it_maps_measured_load_watts_to_a_measured_reading():
    assert to_watt_reading(sample_with(load_watts=140.0, load_source=DEVICE)) == WattReading(
        HOUR_START, 140.0, estimated=False
    )


def test_it_treats_watts_worked_out_from_load_percent_as_measured():
    assert to_watt_reading(sample_with(load_watts=90.0, load_source=WATTS)).estimated is False


def test_it_marks_runtime_estimated_watts_as_estimated():
    assert to_watt_reading(sample_with(load_watts=75.0, load_source=ESTIMATED)).estimated is True


def test_it_skips_samples_where_the_ups_reported_no_watts():
    assert to_watt_reading(sample_with(load_watts=None)) is None


def test_it_skips_failed_polls():
    assert to_watt_reading(Sample(observed_at=HOUR_START, reading=None, error="driver stale")) is None


def test_polled_readings_land_in_energy_history_with_their_estimated_flag():
    energy = build_energy_service(IN_MEMORY_ENERGY_ENV, lambda: HOUR_START + 60)
    readings = [
        sample_reading(observed_at=HOUR_START, load_watts=100.0, load_source=DEVICE),
        UpsReadError("driver stale"),
        sample_reading(observed_at=HOUR_START + 10, load_watts=100.0, load_source=ESTIMATED),
    ]
    poller = ReadingPoller(
        reader=FakeReader(readings),
        clock=lambda: HOUR_START + 5,
        history=deque(maxlen=4),
        interval_sec=5,
        sleeper=lambda _: None,
        listeners=[energy_listener(energy)],
    )

    for _ in readings:
        poller.tick()

    history = energy.history.query(UtcRange(HOUR_START, HOUR_START + 60))
    assert history.stats.current == 100.0
    assert history.totals.covered_seconds == 10.0
    assert history.totals.kwh == 100.0 * 10 / 3_600_000
    assert history.totals.estimated_kwh == history.totals.kwh
    assert [point.estimated for point in history.points] == [False, True]
