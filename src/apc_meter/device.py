from __future__ import annotations

from apc_meter.exceptions import UpsNotFound, UpsProtocolError
from apc_meter.nut_client import NutQueryClient


def resolve_ups_name(client: NutQueryClient, configured_name: str | None) -> str:
    if configured_name:
        return configured_name.strip()
    names = list(client.list_ups())
    if not names:
        raise UpsNotFound("NUT has no UPS devices")
    if len(names) > 1:
        raise UpsProtocolError("multiple UPS devices; set APC_METER_UPS_NAME")
    return names[0]
