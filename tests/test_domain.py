from apc_meter.domain import (
    ON_BATTERY,
    ONLINE,
    UpsIdentity,
    UpsReading,
    parse_optional_float,
    parse_status_tokens,
    reading_from_nut_vars,
)


def make_reading(**overrides):
    values = dict(
        observed_at=1000.0,
        identity=UpsIdentity(manufacturer="APC", model="Back-UPS 1500"),
        status_tokens=frozenset({ONLINE}),
        battery_percent=97.0,
        runtime_seconds=2400,
        load_percent=18.0,
        load_watts=120.0,
        input_voltage=121.0,
        output_voltage=121.0,
        battery_voltage=27.2,
        temperature_c=31.0,
    )
    values.update(overrides)
    return UpsReading(**values)


def test_it_labels_online_status_before_charging_when_on_mains():
    reading = make_reading(status_tokens=frozenset({"OL", "CHRG"}))
    assert reading.status_label() == "Charging"
    assert reading.is_on_mains() is True
    assert reading.is_on_battery() is False


def test_it_labels_on_battery_ahead_of_online_token_noise():
    reading = make_reading(status_tokens=frozenset({"OB", "DISCHRG"}))
    assert reading.status_label() == "On battery"
    assert reading.is_on_battery() is True
    assert reading.is_on_mains() is False


def test_it_labels_forced_shutdown_first():
    reading = make_reading(status_tokens=frozenset({"OB", "LB", "FSD"}))
    assert reading.status_label() == "Forced shutdown"
    assert reading.is_low_battery() is True


def test_it_maps_nut_variables_to_reading():
    reading = reading_from_nut_vars(
        12.5,
        {
            "device.mfr": "American Power Conversion",
            "ups.model": "Back-UPS RS 1500",
            "ups.serial": "ABC123",
            "ups.status": "OL CHRG",
            "battery.charge": "86.4",
            "battery.runtime": "1842",
            "ups.load": "22",
            "ups.realpower": "145",
            "ups.realpower.nominal": "600",
            "input.voltage": "120.5",
            "output.voltage": "120.5",
            "battery.voltage": "27.1",
            "ups.temperature": "33.2",
            "input.transfer.reason": "input voltage out of range",
            "input.transfer.low": "92",
            "input.transfer.high": "139",
            "input.sensitivity": "medium",
            "ups.beeper.status": "disabled",
            "ups.test.result": "Done and passed",
        },
    )
    assert reading.identity.display_name() == "American Power Conversion Back-UPS RS 1500"
    assert reading.battery_percent == 86.4
    assert reading.runtime_seconds == 1842
    assert reading.load_watts == 145.0
    assert reading.load_source == "device"
    assert reading.has_token(ONLINE)
    assert reading.is_charging() is True
    assert reading.input_transfer_reason == "input voltage out of range"
    assert reading.input_is_dead() is False
    assert reading.beeper_status == "disabled"


def test_it_estimates_zero_hid_load_for_be1050g3():
    reading = reading_from_nut_vars(
        1.0,
        {
            "ups.model": "Back-UPS BE1050G3",
            "ups.status": "OL CHRG",
            "battery.charge": "15",
            "battery.runtime": "581",
            "ups.load": "0",
            "ups.realpower.nominal": "600",
            "battery.voltage.nominal": "12.0",
        },
    )
    assert reading.device_load_percent == 0.0
    assert reading.load_source == "estimated"
    assert reading.load_percent == 14.2
    assert reading.load_watts == 85.3
    assert reading.battery_capacity_ah == 9.0


def test_it_prefers_ups_realpower_over_generic_power():
    reading = reading_from_nut_vars(
        1.0,
        {"ups.power": "900", "ups.realpower": "140", "ups.status": "OL"},
    )
    assert reading.load_watts == 140.0


def test_it_parses_empty_numeric_fields_as_missing():
    assert parse_optional_float(None) is None
    assert parse_optional_float("") is None
    assert parse_status_tokens(None) == frozenset()
    assert parse_status_tokens("OB LB") == frozenset({ON_BATTERY, "LB"})


def test_it_treats_zero_input_voltage_as_a_dead_inlet():
    assert make_reading(input_voltage=0.0).input_is_dead() is True
    assert make_reading(input_voltage=None).input_is_dead() is False


def test_public_dict_contains_status_and_identity():
    payload = make_reading().to_public_dict()
    assert payload["display_name"] == "APC Back-UPS 1500"
    assert payload["status"] == "Online"
    assert payload["on_mains"] is True
