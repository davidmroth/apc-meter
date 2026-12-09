from collections import deque
from dataclasses import replace

from energy_cost.domain import WattReading
from apc_meter.commander import UpsCommander
from apc_meter.domain import ON_BATTERY, ONLINE, UpsIdentity, UpsReading
from apc_meter.energy import build_energy_service
from apc_meter.poller import ReadingPoller, Sample
from apc_meter.web import create_app, serialize_history

IN_MEMORY_ENERGY_ENV = {"ENERGY_DB_PATH": ":memory:", "ENERGY_RATE_PER_KWH": "0.15"}
# 2026-10-13T00:00:00Z
HOUR_START = 1_791_849_600.0
HOUR_FROM = "2026-10-13T00:00:00Z"
HOUR_TO = "2026-10-13T01:00:00Z"


def in_memory_energy(now=HOUR_START):
    return build_energy_service(IN_MEMORY_ENERGY_ENV, lambda: now)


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
        beeper_status="enabled",
        test_result="Aborted",
    )


class FakePort:
    def __init__(self, reported, ran=None):
        self.reported = tuple(reported)
        self.ran = ran if ran is not None else []

    def list_commands(self, ups_name):
        return self.reported

    def run_instant_command(self, ups_name, command):
        self.ran.append(command)


def app_with_sample(sample, commander=None, energy=None):
    poller = ReadingPoller(
        reader=FakeReader(),
        clock=lambda: 1.0,
        history=deque([sample], maxlen=8),
        interval_sec=5,
        sleeper=lambda _: None,
    )
    return create_app(poller, energy or in_memory_energy(), commander)


def test_favicon_is_empty_success():
    client = app_with_sample(Sample(1700000000.0, reading(), None)).test_client()
    response = client.get("/favicon.ico")
    assert response.status_code == 204


def test_home_renders_app_name_and_detected_device():
    client = app_with_sample(Sample(1700000000.0, reading(), None)).test_client()
    response = client.get("/")
    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert "<title>UPS Monitor</title>" in html
    assert "<h1 id=\"title\">UPS Monitor</h1>" in html
    assert "Detected device:" in html
    assert 'id="device"' in html
    assert "APC Back-UPS 1500" in html
    assert html.index("UPS Monitor") < html.index("APC Back-UPS 1500")
    assert 'id="status"' in html
    assert 'class="status-badge"' in html
    assert 'id="watts"' in html
    assert 'id="battery"' in html
    assert 'id="load"' in html
    assert 'id="runtime"' in html
    assert 'id="on-battery-elapsed"' in html
    assert 'id="calculated-remaining"' in html
    assert 'id="on-battery-panel"' in html
    assert 'class="page-shell"' in html
    assert 'id="chart"' not in html


def test_page_shell_uses_the_psu_standard_width():
    client = app_with_sample(Sample(1700000000.0, reading(), None)).test_client()
    css = client.get("/static/apc-meter.css").get_data(as_text=True)

    assert "--page-max: 68rem;" in css
    assert "max-width: var(--page-max);" in css
    assert "max-width: 60rem" not in css


def test_home_loads_script_and_styles_from_static_files():
    client = app_with_sample(Sample(1700000000.0, reading(), None)).test_client()
    html = client.get("/").get_data(as_text=True)
    assert "<script>" not in html
    assert "<style>" not in html
    assert client.get("/static/apc-meter.js").status_code == 200
    assert client.get("/static/apc-meter.css").status_code == 200


def test_home_loads_chart_js_from_the_meter_not_a_cdn():
    client = app_with_sample(Sample(1700000000.0, reading(), None)).test_client()
    html = client.get("/").get_data(as_text=True)
    assert 'src="/energy-static/vendor/chart-4.4.4.umd.js"' in html
    assert "cdn.jsdelivr" not in html


def test_home_has_the_energy_now_widget_with_estimates_enabled():
    client = app_with_sample(Sample(1700000000.0, reading(), None)).test_client()
    html = client.get("/").get_data(as_text=True)
    assert 'data-energy-widget="tiles"' in html
    assert 'data-energy-widget="graph"' in html
    assert 'data-energy-widget="settings"' in html
    assert '"reportsEstimates": true' in html
    assert '<script type="module" src="/energy-static/energy-page.js">' in html
    assert 'href="/energy-static/energy.css"' in html


def test_home_does_not_use_device_name_as_application_title():
    client = app_with_sample(Sample(1700000000.0, reading(), None)).test_client()
    html = client.get("/").get_data(as_text=True)
    assert "<title>APC Back-UPS 1500</title>" not in html
    assert "<h1 id=\"title\">APC Back-UPS 1500</h1>" not in html


def test_home_shows_no_device_when_reading_is_missing():
    client = app_with_sample(Sample(9.0, None, "NUT connection failed")).test_client()
    html = client.get("/").get_data(as_text=True)
    assert "<title>UPS Monitor</title>" in html
    assert "No UPS detected" in html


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
    assert payload["display_name"] == "No UPS detected"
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
    assert [control["id"] for control in payload["controls"]] == ["beeper", "battery_test"]
    assert payload["controls"][0]["command"] is None
    assert payload["controls"][1]["available"] is False


def test_command_route_runs_allowlisted_command():
    ran = []
    commander = UpsCommander(
        FakePort(["beeper.mute", "beeper.enable", "beeper.disable"], ran=ran),
        resolve_name=lambda: "apc",
    )
    client = app_with_sample(Sample(1700000000.0, reading(), None), commander).test_client()
    response = client.post("/command", json={"name": "beeper.mute"})
    assert response.status_code == 200
    body = response.get_json()
    assert body["accepted"] is True
    assert ran == ["beeper.mute"]
    beeper = next(control for control in body["controls"] if control["id"] == "beeper")
    assert beeper["on"] is True
    assert beeper["state_label"] == "Muted"


def test_command_route_returns_toggled_controls_immediately():
    commander = UpsCommander(
        FakePort(["beeper.enable", "beeper.disable"]),
        resolve_name=lambda: "apc",
    )
    sample = Sample(1700000000.0, replace(reading(), beeper_status="disabled"), None)
    client = app_with_sample(sample, commander).test_client()
    body = client.post("/command", json={"name": "beeper.enable"}).get_json()
    beeper = next(control for control in body["controls"] if control["id"] == "beeper")
    assert beeper["on"] is True
    assert beeper["command"] == "beeper.disable"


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
    runtime = create_app(poller, in_memory_energy()).test_client().get("/data").get_json()["on_battery_runtime"]
    assert runtime["active"] is True
    assert runtime["elapsed_seconds"] == 180
    assert runtime["charge_at_start"] == 80.0
    assert runtime["estimated_remaining_seconds"] == 3420


def test_home_renders_control_targets():
    client = app_with_sample(Sample(1700000000.0, reading(), None)).test_client()
    html = client.get("/").get_data(as_text=True)
    assert 'id="command-buttons"' in html
    assert 'id="load-source"' in html
    assert 'id="mains-help"' in html


def test_home_hides_empty_operations_and_controls_by_default():
    client = app_with_sample(Sample(1700000000.0, reading(), None)).test_client()
    html = client.get("/").get_data(as_text=True)
    assert 'id="ops" class="ops-section" aria-labelledby="ops-title" hidden' in html
    assert '<div id="controls" hidden>' in html
    assert "Transfer: --" not in html


def test_page_script_ships_the_optimistic_control_logic():
    client = app_with_sample(Sample(1700000000.0, reading(), None)).test_client()
    script = client.get("/static/apc-meter.js").get_data(as_text=True)
    assert "controlRows" in script
    assert "controlEpoch" in script
    assert "commandInFlight" in script
    assert "applyOptimistic" in script
    assert "outcome.body.controls" in script
    assert "isActionableControl" in script
    assert "updateOpsVisibility" in script
    assert "mainsHelpText" in script


def test_data_exposes_control_toggles_instead_of_a_button_row():
    commander = UpsCommander(
        FakePort(
            [
                "beeper.mute",
                "beeper.disable",
                "beeper.enable",
                "test.battery.start.quick",
                "test.battery.stop",
                "test.panel.start",
                "test.panel.stop",
            ]
        ),
        resolve_name=lambda: "apc",
    )
    payload = app_with_sample(
        Sample(1700000000.0, reading(), None), commander
    ).test_client().get("/data").get_json()
    ids = [control["id"] for control in payload["controls"]]
    assert ids == ["beeper", "battery_test", "panel_test"]
    assert payload["controls"][0]["kind"] == "toggle"
    assert payload["controls"][0]["command"] == "beeper.disable"
    assert payload["controls"][0]["secondary"]["name"] == "beeper.mute"


def _record_steady_hour(energy, watts, estimated):
    for step in range(0, 3601, 5):
        energy.recorder.record(WattReading(HOUR_START + step, watts, estimated))


def test_energy_answers_as_the_pc_meter_with_estimated_share():
    energy = in_memory_energy()
    _record_steady_hour(energy, 1000, estimated=True)
    client = app_with_sample(Sample(HOUR_START, reading(), None), energy=energy).test_client()

    body = client.get(f"/energy?from={HOUR_FROM}&to={HOUR_TO}").get_json()

    assert (body["meter"], body["measures"]) == ("apc", "pc")
    assert (body["kwh"], body["cost"], body["estimated_kwh"]) == (1.0, 0.15, 1.0)


def test_readings_mark_estimated_slots_for_the_pc():
    energy = in_memory_energy()
    _record_steady_hour(energy, 400, estimated=True)
    client = app_with_sample(Sample(HOUR_START, reading(), None), energy=energy).test_client()

    body = client.get(f"/readings?from={HOUR_FROM}&to={HOUR_TO}&max_points=10").get_json()

    assert body["points"] and all(point["estimated"] for point in body["points"])


def test_energy_errors_return_400_without_affecting_commands():
    client = app_with_sample(Sample(HOUR_START, reading(), None)).test_client()

    energy_response = client.get(f"/energy?from={HOUR_TO}&to={HOUR_FROM}")
    command_response = client.post("/command", json={"name": "beeper.mute"})

    assert energy_response.status_code == 400
    assert "later than" in energy_response.get_json()["error"]
    assert command_response.status_code == 501


def test_first_time_price_comes_from_the_environment():
    client = app_with_sample(Sample(HOUR_START, reading(), None)).test_client()

    body = client.get("/settings/rates").get_json()

    assert body["current"]["price_per_kwh"] == 0.15
