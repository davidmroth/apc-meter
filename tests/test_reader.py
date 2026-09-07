import pytest

from apc_meter.exceptions import UpsNotFound, UpsProtocolError, UpsReadError
from apc_meter.nut_client import NutQueryClient
from apc_meter.reader import NutUpsReader


class FakeTransport:
    def __init__(self, replies):
        self.replies = replies
        self.commands = []

    def exchange(self, command):
        self.commands.append(command)
        return self.replies[command]


def test_it_reads_the_only_discovered_ups():
    transport = FakeTransport(
        {
            "LIST UPS": [
                "BEGIN LIST UPS",
                'UPS apc "Rack"',
                "END LIST UPS",
            ],
            "LIST VAR apc": [
                "BEGIN LIST VAR apc",
                'VAR apc ups.model "Smart-UPS"',
                'VAR apc ups.status "OL"',
                'VAR apc battery.charge "100"',
                "END LIST VAR apc",
            ],
        }
    )
    reader = NutUpsReader(NutQueryClient(transport), clock=lambda: 42.0)
    reading = reader.read()
    assert reading.identity.model == "Smart-UPS"
    assert reading.battery_percent == 100.0
    assert reading.observed_at == 42.0


def test_it_uses_configured_name_without_discovery():
    transport = FakeTransport(
        {
            "LIST VAR rack": [
                "BEGIN LIST VAR rack",
                'VAR rack ups.status "OB"',
                'VAR rack battery.charge "40"',
                "END LIST VAR rack",
            ]
        }
    )
    reader = NutUpsReader(NutQueryClient(transport), clock=lambda: 1.0, configured_name="rack")
    reading = reader.read()
    assert reading.is_on_battery() is True
    assert transport.commands == ["LIST VAR rack"]


def test_it_rejects_an_empty_ups_list():
    transport = FakeTransport({"LIST UPS": ["BEGIN LIST UPS", "END LIST UPS"]})
    reader = NutUpsReader(NutQueryClient(transport), clock=lambda: 1.0)
    with pytest.raises(UpsNotFound):
        reader.read()


def test_it_rejects_wait_status_as_not_ready():
    transport = FakeTransport(
        {
            "LIST VAR apc": [
                "BEGIN LIST VAR apc",
                'VAR apc ups.status "WAIT"',
                "END LIST VAR apc",
            ]
        }
    )
    reader = NutUpsReader(NutQueryClient(transport), clock=lambda: 1.0, configured_name="apc")
    with pytest.raises(UpsReadError, match="waiting for UPS data"):
        reader.read()


def test_it_rejects_multiple_ups_without_a_configured_name():
    transport = FakeTransport(
        {
            "LIST UPS": [
                "BEGIN LIST UPS",
                'UPS left "A"',
                'UPS right "B"',
                "END LIST UPS",
            ]
        }
    )
    reader = NutUpsReader(NutQueryClient(transport), clock=lambda: 1.0)
    with pytest.raises(UpsProtocolError, match="multiple UPS"):
        reader.read()
