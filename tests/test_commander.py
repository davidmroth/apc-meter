import pytest

from dataclasses import replace

from apc_meter.commander import UpsCommander
from apc_meter.commands import SAFE_INSTANT_COMMANDS
from apc_meter.domain import ON_BATTERY, ONLINE, UpsIdentity, UpsReading
from apc_meter.exceptions import UpsCommandNotAllowed


class FakePort:
    def __init__(self, reported, fail_run=None):
        self.reported = tuple(reported)
        self.fail_run = fail_run
        self.ran = []

    def list_commands(self, ups_name):
        assert ups_name == "apc"
        return self.reported

    def run_instant_command(self, ups_name, command):
        assert ups_name == "apc"
        if self.fail_run:
            raise self.fail_run
        self.ran.append(command)


def online_reading():
    return UpsReading(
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


def battery_reading():
    return UpsReading(
        observed_at=1.0,
        identity=UpsIdentity("APC", "Back-UPS"),
        status_tokens=frozenset({ON_BATTERY, "DISCHRG"}),
        battery_percent=35.0,
        runtime_seconds=1200,
        load_percent=0.0,
        load_watts=None,
        input_voltage=0.0,
        output_voltage=None,
        battery_voltage=12.5,
        temperature_c=None,
    )


def commander(reported):
    return UpsCommander(FakePort(reported), resolve_name=lambda: "apc")


def test_it_exposes_only_allowlisted_commands_the_ups_reports():
    port = FakePort(
        [
            "beeper.mute",
            "load.off",
            "shutdown.reboot",
            "test.battery.start.quick",
            "driver.killpower",
        ]
    )
    available = UpsCommander(port, resolve_name=lambda: "apc").available(online_reading())
    names = [command.name for command in available]
    assert names == ["beeper.mute", "test.battery.start.quick"]
    assert "load.off" not in names
    assert "shutdown.reboot" not in names


def test_it_hides_mains_only_tests_while_on_battery():
    available = commander(
        ["beeper.mute", "test.battery.start.quick"]
    ).available(battery_reading())
    assert [command.name for command in available] == ["beeper.mute"]


def test_it_rejects_forbidden_commands_before_talking_to_the_ups():
    port = FakePort(["load.off"])
    with pytest.raises(UpsCommandNotAllowed, match="not allowed"):
        UpsCommander(port, resolve_name=lambda: "apc").run("load.off", online_reading())
    assert port.ran == []


def test_it_rejects_unknown_commands():
    with pytest.raises(UpsCommandNotAllowed, match="not allowed"):
        commander(["beeper.mute"]).run("beeper.explode", online_reading())


def test_it_rejects_battery_test_while_on_battery():
    port = FakePort(["test.battery.start.quick"])
    with pytest.raises(UpsCommandNotAllowed, match="on battery"):
        UpsCommander(port, resolve_name=lambda: "apc").run(
            "test.battery.start.quick", battery_reading()
        )
    assert port.ran == []


def test_it_runs_an_allowlisted_supported_command():
    port = FakePort(["beeper.mute"])
    accepted = UpsCommander(port, resolve_name=lambda: "apc").run("beeper.mute", battery_reading())
    assert accepted is SAFE_INSTANT_COMMANDS["beeper.mute"]
    assert port.ran == ["beeper.mute"]


def test_it_exposes_toggles_and_remembers_the_started_test():
    port = FakePort(
        [
            "beeper.enable",
            "beeper.disable",
            "test.panel.start",
            "test.panel.stop",
        ]
    )
    subject = UpsCommander(port, resolve_name=lambda: "apc")
    subject.run("test.panel.start", online_reading())
    pending = {
        control.id: control
        for control in subject.controls(replace(online_reading(), test_result="Aborted"))
    }
    assert pending["panel_test"].on is True
    controls = {
        control.id: control
        for control in subject.controls(replace(online_reading(), test_result="In progress"))
    }
    assert controls["panel_test"].on is True
    assert controls["panel_test"].command == "test.panel.stop"


def test_it_shows_beeper_on_before_the_reading_catches_up():
    port = FakePort(["beeper.enable", "beeper.disable"])
    subject = UpsCommander(port, resolve_name=lambda: "apc")
    subject.run("beeper.enable", replace(online_reading(), beeper_status="disabled"))
    controls = {
        control.id: control
        for control in subject.controls(replace(online_reading(), beeper_status="disabled"))
    }
    assert controls["beeper"].on is True
    assert controls["beeper"].command == "beeper.disable"


def test_it_rejects_allowlisted_command_the_ups_does_not_report():
    port = FakePort(["beeper.enable"])
    with pytest.raises(UpsCommandNotAllowed, match="does not support"):
        UpsCommander(port, resolve_name=lambda: "apc").run("beeper.mute", online_reading())
    assert port.ran == []
