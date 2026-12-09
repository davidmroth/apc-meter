import pytest

from apc_meter.domain import UpsIdentity
from apc_meter.exceptions import UpsNotFound, UpsReadError
from apc_meter.smart1500lcd import (
    PRODUCT_ID,
    REPORT_ACTIVE_POWER,
    REPORT_BATTERY_PERCENT,
    REPORT_BATTERY_VOLTAGE,
    REPORT_INPUT_VOLTAGE,
    REPORT_LOAD_PERCENT,
    REPORT_OUTPUT_VOLTAGE,
    REPORT_RUNTIME_SECONDS,
    VENDOR_ID,
    decode_smart1500lcd_reports,
)
from apc_meter.tripplite_reader import TrippLiteHidReader, reading_from_smart1500lcd


class FakeHidDevice:
    def __init__(self, reports, vendor_id=VENDOR_ID, product_id=PRODUCT_ID):
        self.vendor_id = vendor_id
        self.product_id = product_id
        self.manufacturer = "Tripp Lite "
        self.product = "Tripp Lite UPS "
        self.reports = reports
        self.opened = False
        self.fail_open = False
        self.interrupt_pumps = 0

    def open(self):
        if self.fail_open:
            raise FileNotFoundError("missing")
        self.opened = True

    def close(self):
        self.opened = False

    def get_feature_report(self, report_id: int, length: int = 8) -> bytes:
        if not self.opened:
            raise RuntimeError("closed")
        return self.reports[report_id]

    def pump_interrupt(self, timeout_ms: int = 50) -> bytes:
        self.interrupt_pumps += 1
        return b""


PROBED = {
    REPORT_ACTIVE_POWER: bytes([0x47, 0x36, 0x00]),
    REPORT_LOAD_PERCENT: bytes([0x1E, 0x05]),
    REPORT_BATTERY_PERCENT: bytes([0x34, 0x64]),
    REPORT_RUNTIME_SECONDS: bytes([0x35, 0xC6, 0x0C]),
    REPORT_INPUT_VOLTAGE: bytes([0x18, 0xCB, 0x04]),
    REPORT_OUTPUT_VOLTAGE: bytes([0x1B, 0xCA, 0x04]),
    REPORT_BATTERY_VOLTAGE: bytes([0x20, 0x01, 0x01]),
    0x03: bytes([0x03, 0xDC, 0x05]),
    0x04: bytes([0x04, 0x18, 0x00]),
}


def test_it_maps_hid_snapshot_to_whole_pc_watts():
    snapshot = decode_smart1500lcd_reports(PROBED)
    reading = reading_from_smart1500lcd(
        42.0,
        snapshot,
        UpsIdentity("Tripp Lite", "SMART1500LCD"),
    )
    assert reading.load_watts == 54.0
    assert reading.load_percent == 5.0
    assert reading.battery_percent == 100.0
    assert reading.is_on_mains() is True
    assert reading.realpower_nominal == 900.0


def test_reader_polls_hid_and_returns_watts():
    device = FakeHidDevice(PROBED)
    reader = TrippLiteHidReader(
        device, clock=lambda: 99.0, sleeper=lambda _: None
    )
    reading = reader.read()
    assert reading.load_watts == 54.0
    assert reading.identity.model == "SMART1500LCD"
    assert reading.observed_at == 99.0
    assert device.interrupt_pumps >= 1


def test_reader_reports_missing_device():
    device = FakeHidDevice(PROBED)
    device.fail_open = True
    reader = TrippLiteHidReader(device, clock=lambda: 1.0, sleeper=lambda _: None)
    with pytest.raises(UpsNotFound):
        reader.read()


def test_reader_rejects_wrong_usb_ids():
    device = FakeHidDevice(PROBED, vendor_id=0x051D, product_id=0x0002)
    reader = TrippLiteHidReader(device, clock=lambda: 1.0, sleeper=lambda _: None)
    with pytest.raises(UpsNotFound):
        reader.read()


def test_reader_retries_when_load_reports_are_a_zero_glitch():
    good = dict(PROBED)
    zero = dict(PROBED)
    zero[REPORT_ACTIVE_POWER] = bytes([0x47, 0x00, 0x00])
    zero[REPORT_LOAD_PERCENT] = bytes([0x1E, 0x00])

    class Flaky(FakeHidDevice):
        def __init__(self):
            super().__init__(zero)
            self.calls = 0

        def get_feature_report(self, report_id: int, length: int = 8) -> bytes:
            self.calls += 1
            # First full poll uses zeros; later polls use good values.
            source = zero if self.calls <= len(zero) else good
            self.reports = source
            return source[report_id]

    device = Flaky()
    reader = TrippLiteHidReader(device, clock=lambda: 1.0, sleeper=lambda _: None)
    reading = reader.read()
    assert reading.load_watts == 54.0
    assert device.calls > len(zero)


def test_it_estimates_watts_from_percent_when_active_power_is_zero():
    snapshot = decode_smart1500lcd_reports(
        {
            REPORT_ACTIVE_POWER: bytes([0x47, 0x00, 0x00]),
            REPORT_LOAD_PERCENT: bytes([0x1E, 0x0A]),  # 10%
            REPORT_BATTERY_PERCENT: bytes([0x34, 0x64]),
            REPORT_RUNTIME_SECONDS: bytes([0x35, 0xC6, 0x0C]),
            REPORT_INPUT_VOLTAGE: bytes([0x18, 0xCB, 0x04]),
            REPORT_OUTPUT_VOLTAGE: bytes([0x1B, 0xCA, 0x04]),
            REPORT_BATTERY_VOLTAGE: bytes([0x20, 0x01, 0x01]),
            0x03: bytes([0x03, 0xDC, 0x05]),
            0x04: bytes([0x04, 0x18, 0x00]),
        }
    )
    reading = reading_from_smart1500lcd(
        1.0, snapshot, UpsIdentity("Tripp Lite", "SMART1500LCD")
    )
    assert reading.load_percent == 10.0
    assert reading.load_watts == 90.0  # 10% of 900 W nameplate
