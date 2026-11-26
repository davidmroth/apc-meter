from apc_meter.load import (
    DEVICE,
    ESTIMATED,
    WATTS,
    infer_battery_capacity_ah,
    measure_load,
    usable_battery_watt_hours,
)


def test_it_uses_reported_device_load_when_present():
    load = measure_load(
        device_percent=22.0,
        watts=None,
        nominal_watts=600.0,
        charge_percent=15.0,
        runtime_seconds=581,
        capacity_ah=9.0,
        voltage_nominal=12.0,
    )
    assert load.source == DEVICE
    assert load.percent == 22.0
    assert load.watts == 132.0


def test_it_derives_percent_from_watts_when_hid_load_is_zero():
    load = measure_load(
        device_percent=0.0,
        watts=90.0,
        nominal_watts=600.0,
        charge_percent=15.0,
        runtime_seconds=581,
        capacity_ah=9.0,
        voltage_nominal=12.0,
    )
    assert load.source == WATTS
    assert load.percent == 15.0
    assert load.watts == 90.0


def test_it_estimates_be1050_load_from_runtime_when_hid_reports_zero():
    load = measure_load(
        device_percent=0.0,
        watts=None,
        nominal_watts=600.0,
        charge_percent=15.0,
        runtime_seconds=581,
        capacity_ah=9.0,
        voltage_nominal=12.0,
    )
    assert load.source == ESTIMATED
    assert load.device_percent == 0.0
    assert load.percent == 14.2
    assert load.watts == 85.3


def test_it_keeps_watts_when_nominal_power_is_unknown():
    load = measure_load(
        device_percent=0.0,
        watts=140.0,
        nominal_watts=None,
        charge_percent=90.0,
        runtime_seconds=1800,
        capacity_ah=None,
        voltage_nominal=12.0,
    )
    assert load.source == WATTS
    assert load.watts == 140.0
    assert load.percent is None


def test_it_returns_missing_load_when_runtime_cannot_be_inverted():
    load = measure_load(
        device_percent=0.0,
        watts=None,
        nominal_watts=600.0,
        charge_percent=15.0,
        runtime_seconds=0,
        capacity_ah=9.0,
        voltage_nominal=12.0,
    )
    assert load.percent is None
    assert load.watts is None
    assert load.source is None


def test_it_looks_up_be1050g3_battery_capacity():
    assert infer_battery_capacity_ah("Back-UPS BE1050G3", None) == 9.0
    assert infer_battery_capacity_ah("Back-UPS BE1050G3", 8.5) == 8.5
    assert infer_battery_capacity_ah("Unknown", None) is None


def test_it_computes_usable_watt_hours_from_charge():
    assert usable_battery_watt_hours(9.0, 12.0, 15.0) == 13.77
