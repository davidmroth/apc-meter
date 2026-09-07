from collections import deque
from dataclasses import replace

from apc_meter.commander import UpsCommander
from apc_meter.domain import ON_BATTERY, ONLINE, UpsIdentity, UpsReading
from apc_meter.poller import ReadingPoller, Sample
from apc_meter.web import create_app, serialize_history


class FakeReader:
    def read(self):
        raise AssertionError("web tests must not poll hardware")


def reading():
    return UpsReading(
        observed_at=1700000000.0,
        identity=UpsIdentity("APC", "Back-UPS 1500", "SN1"),
        status_tokens=frozenset({ONLINE, "CHRG"}),
        battery_percent=88.0,
        runtime_seconds=2100,
        load_percent=17.0,
        load_watts=110.0,
        input_voltage=121.4,
        output_voltage=121.4,
        battery_voltage=27.0,
        temperature_c=29.0,
    )


class FakePort:
    def __init__(self, reported, ran=None):
        self.reported = tuple(reported)
        self.ran = ran if ran is not None else []

    def list_commands(self, ups_name):
        return self.reported

    def run_instant_command(self, ups_name, command):
        self.ran.append(command)


def app_with_sample(sample, commander=None):
    poller = ReadingPoller(
        reader=FakeReader(),
        clock=lambda: 1.0,
        history=deque([sample], maxlen=8),
        interval_sec=5,
        sleeper=lambda _: None,
    )
    return create_app(poller, commander)


def test_favicon_is_empty_success():
    client = app_with_sample(Sample(1700000000.0, reading(), None)).test_client()
    response = client.get("/favicon.ico")
    assert response.status_code == 204


def test_home_renders_identity_and_status_targets():
    client = app_with_sample(Sample(1700000000.0, reading(), None)).test_client()
    response = client.get("/")
    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert "Back-UPS 1500" in html
    assert 'id="status"' in html
    assert 'id="battery"' in html
    assert 'id="on-battery-elapsed"' in html
    assert 'id="calculated-remaining"' in html
    assert 'id="chart"' in html


def test_data_exposes_current_reading_and_history():
    sample = Sample(1700000000.0, reading(), None)
    payload = serialize_history([sample], sample)
    assert payload["status"] == "Charging"
    assert payload["battery_percent"] == 88.0
    assert payload["battery_percents"] == [88.0]
    assert payload["load_percents"] == [17.0]
    assert payload["last_error"] is None
    assert payload["on_battery_runtime"]["active"] is False


def test_data_route_returns_error_when_sample_failed():
    sample = Sample(9.0, None, "NUT connection failed")
    client = app_with_sample(sample).test_client()
    payload = client.get("/data").get_json()
    assert payload["status"] == "Unavailable"
    assert payload["last_error"] == "NUT connection failed"
    assert payload["battery_percents"] == [None]
    assert payload["mains_transfer"]["commandable"] is False
    assert payload["commands"] == []


def test_data_exposes_safe_commands_and_dead_inlet_explanation():
    sample = Sample(
        1700000000.0,
        replace(
            reading(),
            status_tokens=frozenset({ON_BATTERY, "DISCHRG"}),
            input_voltage=0.0,
            input_transfer_reason="input voltage out of range",
        ),
        None,
    )
    commander = UpsCommander(
        FakePort(["beeper.mute", "load.off", "test.battery.start.quick"]),
        resolve_name=lambda: "apc",
    )
    payload = app_with_sample(sample, commander).test_client().get("/data").get_json()
    assert payload["on_battery"] is True
    assert payload["on_battery_runtime"]["active"] is True
    assert payload["on_battery_runtime"]["charge_at_start"] == 88.0
    assert payload["mains_transfer"]["commandable"] is False
    assert "0 V" in payload["mains_transfer"]["summary"]
    assert [command["name"] for command in payload["commands"]] == ["beeper.mute"]


def test_command_route_runs_allowlisted_command():
    ran = []
    commander = UpsCommander(FakePort(["beeper.mute"], ran=ran), resolve_name=lambda: "apc")
    client = app_with_sample(Sample(1700000000.0, reading(), None), commander).test_client()
    response = client.post("/command", json={"name": "beeper.mute"})
    assert response.status_code == 200
    assert response.get_json()["accepted"] is True
    assert ran == ["beeper.mute"]


def test_command_route_rejects_forbidden_command():
    ran = []
    commander = UpsCommander(FakePort(["load.off"], ran=ran), resolve_name=lambda: "apc")
    client = app_with_sample(Sample(1700000000.0, reading(), None), commander).test_client()
    response = client.post("/command", json={"name": "load.off"})
    assert response.status_code == 400
    assert "not allowed" in response.get_json()["error"]
    assert ran == []


def test_data_exposes_calculated_on_battery_runtime():
    start = replace(
        reading(),
        observed_at=1000.0,
        status_tokens=frozenset({ON_BATTERY, "DISCHRG"}),
        battery_percent=80.0,
        input_voltage=0.0,
    )
    later = replace(
        reading(),
        observed_at=1180.0,
        status_tokens=frozenset({ON_BATTERY, "DISCHRG"}),
        battery_percent=76.0,
        input_voltage=0.0,
    )
    poller = ReadingPoller(
        reader=FakeReader(),
        clock=lambda: 1180.0,
        history=deque(
            [Sample(1000.0, start, None), Sample(1180.0, later, None)],
            maxlen=8,
        ),
        interval_sec=5,
        sleeper=lambda _: None,
    )
    runtime = create_app(poller).test_client().get("/data").get_json()["on_battery_runtime"]
    assert runtime["active"] is True
    assert runtime["elapsed_seconds"] == 180
    assert runtime["charge_at_start"] == 80.0
    assert runtime["estimated_remaining_seconds"] == 3420


def test_home_renders_control_targets():
    client = app_with_sample(Sample(1700000000.0, reading(), None)).test_client()
    html = client.get("/").get_data(as_text=True)
    assert 'id="command-buttons"' in html
    assert 'id="mains-help"' in html
