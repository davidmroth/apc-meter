from __future__ import annotations

from typing import Protocol

from apc_meter.domain import UpsReading, reading_from_nut_vars
from apc_meter.exceptions import UpsNotFound, UpsProtocolError, UpsReadError
from apc_meter.nut_client import NutQueryClient


class Clock(Protocol):
    def __call__(self) -> float:
        """Return the current unix timestamp."""


class UpsReader(Protocol):
    def read(self) -> UpsReading:
        """Return one complete UPS reading."""


class NutUpsReader:
    def __init__(
        self,
        client: NutQueryClient,
        clock: Clock,
        configured_name: str | None = None,
    ) -> None:
        self._client = client
        self._clock = clock
        self._configured_name = configured_name.strip() if configured_name else None

    def read(self) -> UpsReading:
        ups_name = self._resolve_name()
        values = self._client.list_vars(ups_name)
        if not values:
            raise UpsProtocolError(f"UPS {ups_name} returned no variables")
        if values.get("ups.status", "").strip() == "WAIT":
            raise UpsReadError("NUT driver is still waiting for UPS data")
        return reading_from_nut_vars(self._clock(), values)

    def _resolve_name(self) -> str:
        if self._configured_name:
            return self._configured_name
        names = list(self._client.list_ups())
        if not names:
            raise UpsNotFound("NUT has no UPS devices")
        if len(names) > 1:
            raise UpsProtocolError("multiple UPS devices; set APC_METER_UPS_NAME")
        return names[0]
