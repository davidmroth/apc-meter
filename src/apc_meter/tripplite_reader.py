"""UpsReader that talks to a Tripp Lite SMART1500LCD over USB HID."""

from __future__ import annotations

import time
from typing import Callable

from apc_meter.domain import (
    ONLINE,
    ON_BATTERY,
    UpsIdentity,
    UpsReading,
)
from apc_meter.exceptions import UpsNotFound, UpsReadError
from apc_meter.load import measure_load
from apc_meter.smart1500lcd import (
    MANUFACTURER,
    MODEL,
    POLLED_REPORT_IDS,
    PRODUCT_ID,
    REALPOWER_NOMINAL_WATTS,
    VENDOR_ID,
    Smart1500LcdSnapshot,
    decode_smart1500lcd_reports,
    looks_like_zero_load_glitch,
)
from apc_meter.usb_hid import UsbHidDevice


class TrippLiteHidReader:
    """Poll SMART1500LCD feature reports into a domain ``UpsReading``."""

    def __init__(
        self,
        device: UsbHidDevice,
        clock: Callable[[], float],
        *,
        realpower_nominal_watts: float = REALPOWER_NOMINAL_WATTS,
        sleeper: Callable[[float], None] = time.sleep,
    ) -> None:
        self._device = device
        self._clock = clock
        self._realpower_nominal_watts = realpower_nominal_watts
        self._sleep = sleeper
        self._opened = False

    def read(self) -> UpsReading:
        last_error: Exception | None = None
        for attempt in range(5):
            try:
                self._ensure_open()
                reports = self._fetch_reports()
                snapshot = decode_smart1500lcd_reports(reports)
                if looks_like_zero_load_glitch(snapshot) and attempt < 4:
                    self._sleep(0.2)
                    continue
                return reading_from_smart1500lcd(
                    self._clock(),
                    snapshot,
                    self._identity(),
                    self._realpower_nominal_watts,
                )
            except (UpsNotFound, FileNotFoundError) as exc:
                last_error = UpsNotFound(str(exc))
                self._reset()
                if attempt < 4:
                    self._sleep(0.5)
                    continue
                raise last_error from exc
            except Exception as exc:
                last_error = exc
                # Keep the claim on the first failure; only reopen if it persists.
                if attempt == 0:
                    self._sleep(0.2)
                    continue
                self._reset()
                if attempt < 4:
                    self._sleep(0.5)
                    continue
        assert last_error is not None
        if isinstance(last_error, UpsNotFound):
            raise last_error
        raise UpsReadError(f"USB HID read failed: {last_error}") from last_error

    def close(self) -> None:
        self._reset()

    def _ensure_open(self) -> None:
        if self._opened:
            return
        if self._device.vendor_id != VENDOR_ID or self._device.product_id != PRODUCT_ID:
            raise UpsNotFound(
                f"expected Tripp Lite {VENDOR_ID:04x}:{PRODUCT_ID:04x}, "
                f"got {self._device.vendor_id:04x}:{self._device.product_id:04x}"
            )
        self._device.open()
        self._opened = True

    def _fetch_reports(self) -> dict[int, bytes]:
        # Drain interrupt IN before feature polls. The SMART1500LCD drops USB
        # in ~14s without interrupt traffic; the device layer also keep-alives.
        pump = getattr(self._device, "pump_interrupt", None)
        if callable(pump):
            pump(50)
        reports: dict[int, bytes] = {}
        for report_id in POLLED_REPORT_IDS:
            reports[report_id] = self._device.get_feature_report(report_id, 8)
        return reports

    def _identity(self) -> UpsIdentity:
        manufacturer = (self._device.manufacturer or MANUFACTURER).strip() or MANUFACTURER
        product = (self._device.product or MODEL).strip() or MODEL
        # USB product string is generic ("Tripp Lite UPS"); prefer the model name.
        model = MODEL if "UPS" in product.upper() and "SMART" not in product.upper() else product
        return UpsIdentity(manufacturer=manufacturer, model=model)

    def _reset(self) -> None:
        if self._opened:
            try:
                self._device.close()
            except Exception:
                pass
        self._opened = False


def reading_from_smart1500lcd(
    observed_at: float,
    snapshot: Smart1500LcdSnapshot,
    identity: UpsIdentity,
    realpower_nominal_watts: float = REALPOWER_NOMINAL_WATTS,
) -> UpsReading:
    # If ActivePower glitched to 0 while load % is still present, omit watts so
    # measure_load can derive W from percent × nameplate instead of publishing 0.
    watts = snapshot.load_watts
    if (
        watts is not None
        and watts <= 0
        and snapshot.load_percent is not None
        and snapshot.load_percent > 0
    ):
        watts = None
    load = measure_load(
        device_percent=snapshot.load_percent,
        watts=watts,
        nominal_watts=realpower_nominal_watts,
        charge_percent=snapshot.battery_percent,
        runtime_seconds=snapshot.runtime_seconds,
        capacity_ah=None,
        voltage_nominal=snapshot.battery_voltage_nominal,
    )
    return UpsReading(
        observed_at=observed_at,
        identity=identity,
        status_tokens=_status_tokens(snapshot),
        battery_percent=snapshot.battery_percent,
        runtime_seconds=snapshot.runtime_seconds,
        load_percent=load.percent,
        load_watts=load.watts,
        input_voltage=snapshot.input_voltage,
        output_voltage=snapshot.output_voltage,
        battery_voltage=snapshot.battery_voltage,
        temperature_c=None,
        load_source=load.source,
        device_load_percent=snapshot.load_percent,
        realpower_nominal=realpower_nominal_watts,
        battery_capacity_ah=None,
        battery_voltage_nominal=snapshot.battery_voltage_nominal,
    )


def _status_tokens(snapshot: Smart1500LcdSnapshot) -> frozenset[str]:
    if snapshot.input_voltage is not None and snapshot.input_voltage > 50:
        return frozenset({ONLINE})
    if snapshot.input_voltage is not None and snapshot.input_voltage <= 0:
        return frozenset({ON_BATTERY})
    return frozenset({ONLINE})


def open_tripplite_device() -> UsbHidDevice:
    from apc_meter.smart1500lcd import INTERRUPT_ENDPOINT
    from apc_meter.usb_hid import PyUsbHidDevice

    return PyUsbHidDevice(
        VENDOR_ID,
        PRODUCT_ID,
        interrupt_endpoint=INTERRUPT_ENDPOINT,
    )
