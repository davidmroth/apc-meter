from collections import deque

from apc_meter.domain import ON_BATTERY, ONLINE, UpsIdentity, UpsReading
from apc_meter.exceptions import UpsReadError
from apc_meter.poller import ReadingPoller


class FakeReader:
    def __init__(self, outcomes):
        self.outcomes = list(outcomes)

    def read(self):
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


def sample_reading(**overrides):
    values = dict(
        observed_at=10.0,
        identity=UpsIdentity("APC", "Test"),
        status_tokens=frozenset({ONLINE}),
        battery_percent=90.0,
        runtime_seconds=1000,
        load_percent=20.0,
        load_watts=80.0,
        input_voltage=120.0,
        output_voltage=120.0,
        battery_voltage=27.0,
        temperature_c=30.0,
    )
    values.update(overrides)
    return UpsReading(**values)


def test_it_appends_successful_readings():
    history = deque(maxlen=4)
    poller = ReadingPoller(
        reader=FakeReader([sample_reading()]),
        clock=lambda: 99.0,
        history=history,
        interval_sec=5,
        sleeper=lambda _: None,
    )
    sample = poller.tick()
    assert sample.error is None
    assert sample.reading.battery_percent == 90.0
    assert poller.latest() is sample


def test_it_records_domain_errors_without_raising():
    history = deque(maxlen=4)
    poller = ReadingPoller(
        reader=FakeReader([UpsReadError("driver stale")]),
        clock=lambda: 15.0,
        history=history,
        interval_sec=5,
        sleeper=lambda _: None,
    )
    sample = poller.tick()
    assert sample.reading is None
    assert sample.error == "driver stale"
    assert sample.observed_at == 15.0


def test_it_hands_every_sample_to_each_listener_after_storing_it():
    history = deque(maxlen=4)
    first_seen, second_seen = [], []
    poller = ReadingPoller(
        reader=FakeReader([sample_reading(), UpsReadError("driver stale")]),
        clock=lambda: 15.0,
        history=history,
        interval_sec=5,
        sleeper=lambda _: None,
        listeners=[first_seen.append, second_seen.append],
    )
    good = poller.tick()
    failed = poller.tick()
    assert first_seen == [good, failed]
    assert second_seen == [good, failed]
    assert list(history) == [good, failed]


def test_it_stops_when_continue_predicate_is_false():
    sleeps = []
    poller = ReadingPoller(
        reader=FakeReader([sample_reading(), sample_reading()]),
        clock=lambda: 1.0,
        history=deque(maxlen=4),
        interval_sec=3,
        sleeper=sleeps.append,
    )
    remaining = {"ticks": 2}

    def should_continue():
        if remaining["ticks"] == 0:
            return False
        remaining["ticks"] -= 1
        return True

    poller.run_forever(should_continue)
    assert len(poller.samples()) == 2
    assert sleeps == [3, 3]


def test_it_tracks_on_battery_runtime_across_ticks():
    clock = {"now": 1180.0}
    first = sample_reading(
        observed_at=1000.0,
        status_tokens=frozenset({ON_BATTERY, "DISCHRG"}),
        battery_percent=80.0,
        input_voltage=0.0,
    )
    second = sample_reading(
        observed_at=1180.0,
        status_tokens=frozenset({ON_BATTERY, "DISCHRG"}),
        battery_percent=76.0,
        input_voltage=0.0,
    )
    poller = ReadingPoller(
        reader=FakeReader([first, second]),
        clock=lambda: clock["now"],
        history=deque(maxlen=8),
        interval_sec=5,
        sleeper=lambda _: None,
    )
    poller.tick()
    clock["now"] = 1180.0
    poller.tick()
    runtime = poller.on_battery_runtime()
    assert runtime.active is True
    assert runtime.elapsed_seconds == 180
    assert runtime.estimated_remaining_seconds == 3420
