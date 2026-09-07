from apc_meter.battery_runtime import (
    OnBatteryRuntimeTracker,
    estimate_remaining_from_discharge,
    idle_on_battery_runtime,
)
from apc_meter.domain import ON_BATTERY, ONLINE, UpsIdentity, UpsReading


def reading(*, observed_at, on_battery, battery_percent, runtime_seconds=1800):
    tokens = frozenset({ON_BATTERY, "DISCHRG"}) if on_battery else frozenset({ONLINE})
    return UpsReading(
        observed_at=observed_at,
        identity=UpsIdentity("APC", "Back-UPS"),
        status_tokens=tokens,
        battery_percent=battery_percent,
        runtime_seconds=runtime_seconds,
        load_percent=0.0,
        load_watts=None,
        input_voltage=0.0 if on_battery else 120.0,
        output_voltage=120.0,
        battery_voltage=27.0,
        temperature_c=30.0,
    )


def test_idle_runtime_is_inactive():
    idle = idle_on_battery_runtime(900)
    assert idle.active is False
    assert idle.elapsed_seconds is None
    assert idle.device_runtime_seconds == 900


def test_it_does_not_estimate_until_enough_time_has_passed():
    assert estimate_remaining_from_discharge(30, 80.0, 78.0) is None


def test_it_does_not_estimate_without_a_measurable_drop():
    assert estimate_remaining_from_discharge(120, 80.0, 79.6) is None


def test_it_estimates_remaining_from_observed_discharge():
    estimate = estimate_remaining_from_discharge(120, 80.0, 76.0)
    assert estimate is not None
    assert estimate.remaining_seconds == 2280
    assert estimate.percent_per_hour == 120.0


def test_it_reports_zero_remaining_when_charge_is_gone():
    estimate = estimate_remaining_from_discharge(120, 10.0, 0.0)
    assert estimate is not None
    assert estimate.remaining_seconds == 0


def test_tracker_starts_a_session_on_first_battery_reading():
    tracker = OnBatteryRuntimeTracker()
    tracker.observe(reading(observed_at=1000.0, on_battery=True, battery_percent=69.0))
    snapshot = tracker.snapshot(1060.0)
    assert snapshot.active is True
    assert snapshot.started_at == 1000.0
    assert snapshot.elapsed_seconds == 60
    assert snapshot.charge_at_start == 69.0
    assert snapshot.charge_now == 69.0
    assert snapshot.estimated_remaining_seconds is None
    assert snapshot.device_runtime_seconds == 1800


def test_tracker_keeps_start_charge_and_estimates_after_a_drop():
    tracker = OnBatteryRuntimeTracker()
    tracker.observe(reading(observed_at=1000.0, on_battery=True, battery_percent=69.0))
    tracker.observe(reading(observed_at=1180.0, on_battery=True, battery_percent=66.0))
    snapshot = tracker.snapshot(1180.0)
    assert snapshot.charge_at_start == 69.0
    assert snapshot.elapsed_seconds == 180
    assert snapshot.estimated_remaining_seconds == 3960
    assert snapshot.discharge_percent_per_hour == 60.0


def test_tracker_ignores_failed_reads_without_resetting_the_session():
    tracker = OnBatteryRuntimeTracker()
    tracker.observe(reading(observed_at=1000.0, on_battery=True, battery_percent=50.0))
    tracker.observe(None)
    snapshot = tracker.snapshot(1030.0)
    assert snapshot.active is True
    assert snapshot.started_at == 1000.0
    assert snapshot.elapsed_seconds == 30


def test_tracker_clears_when_the_ups_returns_to_mains():
    tracker = OnBatteryRuntimeTracker()
    tracker.observe(reading(observed_at=1000.0, on_battery=True, battery_percent=40.0))
    tracker.observe(reading(observed_at=1100.0, on_battery=False, battery_percent=41.0))
    snapshot = tracker.snapshot(1100.0)
    assert snapshot.active is False
    assert snapshot.elapsed_seconds is None
    assert snapshot.device_runtime_seconds == 1800


def test_tracker_records_start_charge_when_it_arrives_late():
    tracker = OnBatteryRuntimeTracker()
    tracker.observe(reading(observed_at=1000.0, on_battery=True, battery_percent=None))
    tracker.observe(reading(observed_at=1010.0, on_battery=True, battery_percent=55.0))
    snapshot = tracker.snapshot(1010.0)
    assert snapshot.started_at == 1000.0
    assert snapshot.charge_at_start == 55.0
