from __future__ import annotations

from typing import Callable, Mapping, Protocol

from apc_meter.commands import SAFE_INSTANT_COMMANDS, InstantCommand
from apc_meter.control_intent import ControlIntent
from apc_meter.controls import Control, build_controls
from apc_meter.domain import UpsReading
from apc_meter.exceptions import UpsCommandNotAllowed


class CommandPort(Protocol):
    def list_commands(self, ups_name: str) -> tuple[str, ...]:
        """Return instant-command names reported by the UPS."""

    def run_instant_command(self, ups_name: str, command: str) -> None:
        """Execute one authenticated NUT instant command."""


class UpsCommander:
    def __init__(
        self,
        port: CommandPort,
        resolve_name: Callable[[], str],
        catalog: Mapping[str, InstantCommand] | None = None,
        clock=None,
    ) -> None:
        self._port = port
        self._resolve_name = resolve_name
        self._catalog = dict(catalog or SAFE_INSTANT_COMMANDS)
        self._intent = ControlIntent(clock=clock)

    def available(self, reading: UpsReading | None) -> list[InstantCommand]:
        supported = set(self._port.list_commands(self._resolve_name()))
        on_battery = bool(reading and reading.is_on_battery())
        return [
            command
            for command in self._catalog.values()
            if command.name in supported
            and (command.allowed_on_battery or not on_battery)
        ]

    def controls(self, reading: UpsReading | None) -> list[Control]:
        self._intent.reconcile(reading)
        supported = set(self._port.list_commands(self._resolve_name()))
        return build_controls(
            self._intent.apply_to_reading(reading),
            supported,
            self._intent.last_test,
        )

    def run(self, command_name: str, reading: UpsReading | None) -> InstantCommand:
        command = self._require_catalog_command(command_name)
        if reading and reading.is_on_battery() and not command.allowed_on_battery:
            raise UpsCommandNotAllowed(
                "this command is not available while the UPS is on battery"
            )
        if command.name not in self._port.list_commands(self._resolve_name()):
            raise UpsCommandNotAllowed(f"UPS does not support {command.name}")
        self._port.run_instant_command(self._resolve_name(), command.name)
        self._intent.remember(command.name, reading)
        return command

    def _require_catalog_command(self, command_name: str) -> InstantCommand:
        if not isinstance(command_name, str):
            raise UpsCommandNotAllowed("command is not allowed")
        command = self._catalog.get(command_name)
        if command is None:
            raise UpsCommandNotAllowed(f"command is not allowed: {command_name}")
        return command
