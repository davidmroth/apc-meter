"""USB HID feature-report access for UPS meters.

Runtime uses PyUSB. Tests inject a fake device that returns canned reports.

The SMART1500LCD drops the USB link after ~14s if only feature reports are used.
Pumping the interrupt IN endpoint about once per second keeps the claim stable.
"""

from __future__ import annotations

import logging
import threading
from typing import Protocol

logger = logging.getLogger(__name__)

# SMART1500LCD HID interface exposes a single interrupt IN endpoint.
DEFAULT_INTERRUPT_ENDPOINT = 0x81
DEFAULT_KEEPALIVE_INTERVAL_SEC = 1.0


class UsbHidDevice(Protocol):
    """Minimal HID UPS device: claim, read feature reports, release."""

    vendor_id: int
    product_id: int
    manufacturer: str | None
    product: str | None

    def open(self) -> None:
        """Claim the HID interface (detach kernel driver if needed)."""

    def close(self) -> None:
        """Release the interface."""

    def get_feature_report(self, report_id: int, length: int = 8) -> bytes:
        """HID GET_REPORT (Feature) for ``report_id``."""

    def pump_interrupt(self, timeout_ms: int = 50) -> bytes:
        """Read one interrupt IN packet (empty on timeout)."""


class PyUsbHidDevice:
    """PyUSB-backed HID device opener for a single vendor/product pair."""

    def __init__(
        self,
        vendor_id: int,
        product_id: int,
        *,
        interrupt_endpoint: int = DEFAULT_INTERRUPT_ENDPOINT,
        keepalive_interval_sec: float = DEFAULT_KEEPALIVE_INTERVAL_SEC,
    ) -> None:
        self.vendor_id = vendor_id
        self.product_id = product_id
        self.manufacturer: str | None = None
        self.product: str | None = None
        self._interrupt_endpoint = interrupt_endpoint
        self._keepalive_interval_sec = keepalive_interval_sec
        self._device = None
        self._claimed = False
        self._lock = threading.Lock()
        self._keepalive_stop = threading.Event()
        self._keepalive_thread: threading.Thread | None = None

    def open(self) -> None:
        import usb.core
        import usb.util

        self.close()
        with self._lock:
            device = usb.core.find(idVendor=self.vendor_id, idProduct=self.product_id)
            if device is None:
                raise FileNotFoundError(
                    f"USB device {self.vendor_id:04x}:{self.product_id:04x} not found"
                )
            try:
                if device.is_kernel_driver_active(0):
                    device.detach_kernel_driver(0)
            except (ValueError, NotImplementedError, usb.core.USBError):
                pass
            # Do not call set_configuration(): on this UPS it can force a USB reset
            # and the ActivePower reading briefly collapses to 0.
            usb.util.claim_interface(device, 0)
            self._device = device
            self._claimed = True
            try:
                self.manufacturer = usb.util.get_string(device, device.iManufacturer)
            except Exception:
                self.manufacturer = None
            try:
                self.product = usb.util.get_string(device, device.iProduct)
            except Exception:
                self.product = None
        self._start_keepalive()

    def close(self) -> None:
        self._stop_keepalive()
        with self._lock:
            self._close_locked()

    def get_feature_report(self, report_id: int, length: int = 8) -> bytes:
        with self._lock:
            if self._device is None:
                raise RuntimeError("USB HID device is not open")
            import usb.core
            import usb.util

            request_type = usb.util.build_request_type(
                usb.util.CTRL_IN,
                usb.util.CTRL_TYPE_CLASS,
                usb.util.CTRL_RECIPIENT_INTERFACE,
            )
            # bRequest GET_REPORT=0x01; wValue = (Feature=0x03 << 8) | report_id
            try:
                data = self._device.ctrl_transfer(
                    request_type,
                    0x01,
                    (0x03 << 8) | report_id,
                    0,
                    length,
                    timeout=1000,
                )
            except usb.core.USBError as exc:
                # Force a full reopen on the next poll after disconnect/re-enumerate.
                raise RuntimeError(f"feature report 0x{report_id:02x} failed: {exc}") from exc
            return bytes(data)

    def pump_interrupt(self, timeout_ms: int = 50) -> bytes:
        with self._lock:
            return self._pump_interrupt_locked(timeout_ms)

    def _pump_interrupt_locked(self, timeout_ms: int) -> bytes:
        if self._device is None:
            raise RuntimeError("USB HID device is not open")
        import usb.core

        try:
            data = self._device.read(self._interrupt_endpoint, 8, timeout=timeout_ms)
            return bytes(data)
        except usb.core.USBTimeoutError:
            return b""
        except usb.core.USBError as exc:
            errno = getattr(exc, "errno", None)
            if errno in (110, 60) or "timed out" in str(exc).lower():
                return b""
            raise RuntimeError(f"interrupt read failed: {exc}") from exc

    def _start_keepalive(self) -> None:
        self._keepalive_stop.clear()
        thread = threading.Thread(
            target=self._keepalive_loop,
            name="tripplite-hid-keepalive",
            daemon=True,
        )
        self._keepalive_thread = thread
        thread.start()

    def _stop_keepalive(self) -> None:
        self._keepalive_stop.set()
        thread = self._keepalive_thread
        self._keepalive_thread = None
        if thread is not None and thread.is_alive() and thread is not threading.current_thread():
            thread.join(timeout=2.0)

    def _keepalive_loop(self) -> None:
        interval = max(0.2, float(self._keepalive_interval_sec))
        while not self._keepalive_stop.wait(interval):
            try:
                with self._lock:
                    if self._device is None or not self._claimed:
                        return
                    self._pump_interrupt_locked(50)
            except Exception as exc:
                logger.debug("HID keep-alive interrupted: %s", exc)
                return

    def _close_locked(self) -> None:
        if self._device is None:
            self._claimed = False
            return
        import usb.util

        try:
            if self._claimed:
                usb.util.release_interface(self._device, 0)
        except Exception:
            pass
        try:
            usb.util.dispose_resources(self._device)
        finally:
            self._device = None
            self._claimed = False
