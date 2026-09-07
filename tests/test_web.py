from collections import deque

from apc_meter.domain import ONLINE, UpsIdentity, UpsReading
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


def app_with_sample(sample):
    poller = ReadingPoller(
        reader=FakeReader(),
        clock=lambda: 1.0,
        history=deque([sample], maxlen=8),
        interval_sec=5,
        sleeper=lambda _: None,
    )
    return create_app(poller)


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
    assert 'id="chart"' in html


def test_data_exposes_current_reading_and_history():
    sample = Sample(1700000000.0, reading(), None)
    payload = serialize_history([sample], sample)
    assert payload["status"] == "Charging"
    assert payload["battery_percent"] == 88.0
    assert payload["battery_percents"] == [88.0]
    assert payload["load_percents"] == [17.0]
    assert payload["last_error"] is None


def test_data_route_returns_error_when_sample_failed():
    sample = Sample(9.0, None, "NUT connection failed")
    client = app_with_sample(sample).test_client()
    payload = client.get("/data").get_json()
    assert payload["status"] == "Unavailable"
    assert payload["last_error"] == "NUT connection failed"
    assert payload["battery_percents"] == [None]
