from __future__ import annotations

from dataclasses import dataclass

from apc_meter.domain import UpsReading


@dataclass(frozen=True)
class InstantCommand:
    name: str
    label: str
    description: str
    kind: str
    allowed_on_battery: bool = True

    def to_public_dict(self) -> dict[str, object]:
        return {
            "name": self.name,
            "label": self.label,
            "description": self.description,
            "kind": self.kind,
            "allowed_on_battery": self.allowed_on_battery,
        }


@dataclass(frozen=True)
class MainsTransfer:
    automatic: bool
    commandable: bool
    summary: str

    def to_public_dict(self) -> dict[str, object]:
        return {
            "automatic": self.automatic,
            "commandable": self.commandable,
            "summary": self.summary,
        }


SAFE_INSTANT_COMMANDS: dict[str, InstantCommand] = {
    "beeper.mute": InstantCommand(
        name="beeper.mute",
        label="Mute beeper",
        description="Temporarily silence the UPS beeper.",
        kind="beeper",
    ),
    "beeper.disable": InstantCommand(
        name="beeper.disable",
        label="Disable beeper",
        description="Turn the UPS beeper off until it is enabled again.",
        kind="beeper",
    ),
    "beeper.enable": InstantCommand(
        name="beeper.enable",
        label="Enable beeper",
        description="Turn the UPS beeper back on.",
        kind="beeper",
    ),
    "test.battery.start.quick": InstantCommand(
        name="test.battery.start.quick",
        label="Quick battery test",
        description="Run a short self-test. Available only while the UPS is on mains.",
        kind="test",
        allowed_on_battery=False,
    ),
    "test.battery.stop": InstantCommand(
        name="test.battery.stop",
        label="Stop battery test",
        description="Stop a battery self-test that is already running.",
        kind="test",
    ),
    "test.panel.start": InstantCommand(
        name="test.panel.start",
        label="Test panel",
        description="Exercise the UPS front-panel indicators.",
        kind="test",
    ),
    "test.panel.stop": InstantCommand(
        name="test.panel.stop",
        label="Stop panel test",
        description="Stop a front-panel test.",
        kind="test",
    ),
}


def explain_mains_transfer(reading: UpsReading | None) -> MainsTransfer:
    if reading is None:
        return MainsTransfer(
            automatic=True,
            commandable=False,
            summary=(
                "This UPS returns to mains by itself when the inlet voltage is in range. "
                "There is no software command to force that transfer."
            ),
        )
    if not reading.is_on_battery():
        return MainsTransfer(
            automatic=True,
            commandable=False,
            summary=(
                "The UPS is on mains. Transfer is automatic on this model; "
                "there is no software switch to force it."
            ),
        )
    if reading.input_is_dead():
        return MainsTransfer(
            automatic=True,
            commandable=False,
            summary=(
                "The UPS is on battery because it sees 0 V at the inlet. "
                "Restore wall power at the UPS plug (outlet, GFCI, or a shared strip). "
                "It will transfer back on its own; this model has no command to force mains."
            ),
        )
    reason = reading.input_transfer_reason or "the inlet voltage is out of range"
    return MainsTransfer(
        automatic=True,
        commandable=False,
        summary=(
            f"The UPS is on battery because {reason}. "
            "It returns to mains automatically when voltage is back between the transfer points. "
            "There is no software command to force that."
        ),
    )
