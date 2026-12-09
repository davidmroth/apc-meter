"""Command port used when instant UPS controls are not wired over HID yet."""

from __future__ import annotations

from apc_meter.exceptions import UpsCommandNotAllowed


class NoopCommandPort:
    """Reports no supported instant commands."""

    def list_commands(self, ups_name: str) -> tuple[str, ...]:
        return ()

    def run_instant_command(self, ups_name: str, command: str) -> None:
        raise UpsCommandNotAllowed(f"UPS does not support {command}")
