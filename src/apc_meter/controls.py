from __future__ import annotations

from dataclasses import dataclass

from apc_meter.commands import InstantCommand, SAFE_INSTANT_COMMANDS
from apc_meter.domain import UpsReading

TEST_IN_PROGRESS = "In progress"
BEEPER_ON_STATES = frozenset({"enabled", "muted"})
BATTERY_TEST = "battery"
PANEL_TEST = "panel"
START_TO_TEST = {
    "test.battery.start.quick": BATTERY_TEST,
    "test.panel.start": PANEL_TEST,
}
STOP_COMMANDS = frozenset({"test.battery.stop", "test.panel.stop"})


@dataclass(frozen=True)
class Control:
    id: str
    label: str
    kind: str
    on: bool
    command: str | None
    available: bool
    state_label: str
    description: str
    secondary: InstantCommand | None = None

    def to_public_dict(self) -> dict[str, object]:
        payload = {
            "id": self.id,
            "label": self.label,
            "kind": self.kind,
            "on": self.on,
            "command": self.command,
            "available": self.available,
            "state_label": self.state_label,
            "description": self.description,
        }
        if self.secondary is not None:
            payload["secondary"] = self.secondary.to_public_dict()
        return payload


def is_test_running(reading: UpsReading | None) -> bool:
    return bool(reading and reading.test_result == TEST_IN_PROGRESS)


def beeper_is_on(reading: UpsReading | None) -> bool:
    return bool(reading and reading.beeper_status in BEEPER_ON_STATES)


def beeper_is_muted(reading: UpsReading | None) -> bool:
    return bool(reading and reading.beeper_status == "muted")


def running_test_kind(reading: UpsReading | None, last_test: str | None) -> str | None:
    if not is_test_running(reading):
        return None
    if last_test == PANEL_TEST:
        return PANEL_TEST
    return BATTERY_TEST


def remember_test_command(command_name: str, previous: str | None) -> str | None:
    if command_name in START_TO_TEST:
        return START_TO_TEST[command_name]
    if command_name in STOP_COMMANDS:
        return None
    return previous


def _catalog(name: str) -> InstantCommand:
    return SAFE_INSTANT_COMMANDS[name]


def _supported(supported: set[str], name: str) -> bool:
    return name in supported


def _beeper_control(reading: UpsReading | None, supported: set[str]) -> Control | None:
    has_enable = _supported(supported, "beeper.enable")
    has_disable = _supported(supported, "beeper.disable")
    has_mute = _supported(supported, "beeper.mute")
    if not (has_enable or has_disable or has_mute):
        return None
    on = beeper_is_on(reading)
    if on:
        command = "beeper.disable" if _supported(supported, "beeper.disable") else None
    else:
        command = "beeper.enable" if _supported(supported, "beeper.enable") else None
    mute = None
    if on and not beeper_is_muted(reading) and _supported(supported, "beeper.mute"):
        mute = _catalog("beeper.mute")
    return Control(
        id="beeper",
        label="Beeper",
        kind="toggle",
        on=on,
        command=command,
        available=command is not None,
        state_label="Muted" if beeper_is_muted(reading) else ("On" if on else "Off"),
        description="Silence or restore the UPS beeper.",
        secondary=mute,
    )


def _test_control(
    *,
    control_id: str,
    label: str,
    start_name: str,
    stop_name: str,
    on: bool,
    reading: UpsReading | None,
    supported: set[str],
    description: str,
) -> Control | None:
    if not (_supported(supported, start_name) or _supported(supported, stop_name)):
        return None
    start = _catalog(start_name)
    blocked = bool(reading and reading.is_on_battery() and not start.allowed_on_battery)
    if on:
        command = stop_name if _supported(supported, stop_name) else None
        available = command is not None
    else:
        command = start_name if _supported(supported, start_name) else None
        available = command is not None and not blocked
        if blocked:
            command = None
    return Control(
        id=control_id,
        label=label,
        kind="toggle",
        on=on,
        command=command if available else None,
        available=available,
        state_label="Running" if on else "Off",
        description=description,
    )


def build_controls(
    reading: UpsReading | None,
    supported: set[str],
    last_test: str | None = None,
) -> list[Control]:
    active_test = running_test_kind(reading, last_test)
    controls = [
        _beeper_control(reading, supported),
        _test_control(
            control_id="battery_test",
            label="Battery test",
            start_name="test.battery.start.quick",
            stop_name="test.battery.stop",
            on=active_test == BATTERY_TEST,
            reading=reading,
            supported=supported,
            description="Run or stop a quick battery self-test.",
        ),
        _test_control(
            control_id="panel_test",
            label="Panel test",
            start_name="test.panel.start",
            stop_name="test.panel.stop",
            on=active_test == PANEL_TEST,
            reading=reading,
            supported=supported,
            description="Run or stop the front-panel indicator test.",
        ),
    ]
    return [control for control in controls if control is not None]
