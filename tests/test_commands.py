from apc_meter.commands import explain_mains_transfer
from apc_meter.domain import ON_BATTERY, ONLINE, UpsIdentity, UpsReading


def reading(**overrides):
    values = dict(
        observed_at=1.0,
        identity=UpsIdentity("APC", "Back-UPS"),
        status_tokens=frozenset({ONLINE}),
        battery_percent=90.0,
        runtime_seconds=1800,
        load_percent=10.0,
        load_watts=60.0,
        input_voltage=120.0,
        output_voltage=120.0,
        battery_voltage=13.0,
        temperature_c=30.0,
    )
    values.update(overrides)
    return UpsReading(**values)


def test_it_explains_automatic_mains_while_online():
    transfer = explain_mains_transfer(reading())
    assert transfer.automatic is True
    assert transfer.commandable is False
    assert "no software switch" in transfer.summary


def test_it_explains_dead_inlet_cannot_be_commanded_back_to_mains():
    transfer = explain_mains_transfer(
        reading(
            status_tokens=frozenset({ON_BATTERY, "DISCHRG"}),
            input_voltage=0.0,
            input_transfer_reason="input voltage out of range",
        )
    )
    assert transfer.commandable is False
    assert "0 V" in transfer.summary
    assert "no command to force mains" in transfer.summary


def test_it_explains_out_of_range_inlet_without_zero_voltage():
    transfer = explain_mains_transfer(
        reading(
            status_tokens=frozenset({ON_BATTERY}),
            input_voltage=80.0,
            input_transfer_reason="input voltage out of range",
        )
    )
    assert "input voltage out of range" in transfer.summary
    assert transfer.commandable is False
