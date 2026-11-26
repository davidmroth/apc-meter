from apc_meter.controls import (
    beeper_is_on,
    build_controls,
    remember_test_command,
    running_test_kind,
)
from apc_meter.domain import ON_BATTERY, ONLINE, UpsIdentity, UpsReading


ALL_SAFE = {
    "beeper.mute",
    "beeper.disable",
    "beeper.enable",
    "test.battery.start.quick",
    "test.battery.stop",
    "test.panel.start",
    "test.panel.stop",
}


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
        beeper_status="enabled",
        test_result="Aborted",
    )
    values.update(overrides)
    return UpsReading(**values)


def by_id(controls):
    return {control.id: control for control in controls}


def test_it_builds_beeper_toggle_on_with_mute_action():
    controls = by_id(build_controls(reading(), ALL_SAFE))
    beeper = controls["beeper"]
    assert beeper.on is True
    assert beeper.command == "beeper.disable"
    assert beeper.state_label == "On"
    assert beeper.secondary.name == "beeper.mute"


def test_it_shows_mute_only_beeper_when_enable_is_missing():
    controls = by_id(build_controls(reading(), {"beeper.mute"}))
    beeper = controls["beeper"]
    assert beeper.command is None
    assert beeper.available is False
    assert beeper.secondary.name == "beeper.mute"


def test_it_builds_beeper_toggle_off_without_mute():
    controls = by_id(build_controls(reading(beeper_status="disabled"), ALL_SAFE))
    beeper = controls["beeper"]
    assert beeper.on is False
    assert beeper.command == "beeper.enable"
    assert beeper.secondary is None
    assert beeper_is_on(reading(beeper_status="disabled")) is False


def test_it_labels_muted_beeper_as_on():
    controls = by_id(build_controls(reading(beeper_status="muted"), ALL_SAFE))
    assert controls["beeper"].on is True
    assert controls["beeper"].state_label == "Muted"
    assert controls["beeper"].secondary is None


def test_it_disables_battery_test_while_on_battery():
    controls = by_id(
        build_controls(
            reading(status_tokens=frozenset({ON_BATTERY, "DISCHRG"}), input_voltage=0.0),
            ALL_SAFE,
        )
    )
    assert controls["battery_test"].available is False
    assert controls["battery_test"].command is None
    assert controls["panel_test"].available is True


def test_it_turns_battery_test_on_while_in_progress():
    controls = by_id(
        build_controls(reading(test_result="In progress"), ALL_SAFE, last_test="battery")
    )
    assert controls["battery_test"].on is True
    assert controls["battery_test"].command == "test.battery.stop"
    assert controls["panel_test"].on is False


def test_it_turns_panel_test_on_from_last_started_command():
    controls = by_id(
        build_controls(reading(test_result="In progress"), ALL_SAFE, last_test="panel")
    )
    assert running_test_kind(reading(test_result="In progress"), "panel") == "panel"
    assert controls["panel_test"].on is True
    assert controls["panel_test"].command == "test.panel.stop"
    assert controls["battery_test"].on is False


def test_it_remembers_which_test_was_started():
    assert remember_test_command("test.panel.start", None) == "panel"
    assert remember_test_command("test.battery.stop", "battery") is None
    assert remember_test_command("beeper.mute", "battery") == "battery"
