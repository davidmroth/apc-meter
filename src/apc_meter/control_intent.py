from __future__ import annotations

from dataclasses import replace

from apc_meter.controls import (
    START_TO_TEST,
    STOP_COMMANDS,
    TEST_IN_PROGRESS,
    remember_test_command,
)
from apc_meter.domain import UpsReading

BEEPER_COMMAND_TO_STATUS = {
    "beeper.enable": "enabled",
    "beeper.disable": "disabled",
    "beeper.mute": "muted",
}

BEEPER_HOLD_SEC = 20.0
UNCONFIRMED_TEST_SEC = 6.0
COMPLETED_TEST_RESULTS = frozenset({"Done", "Passed", "Failed", "OK", "Success"})


class ControlIntent:
    """Hold a just-issued control until the UPS reading catches up."""

    def __init__(self, clock=None) -> None:
        self._clock = clock or _monotonic
        self.pending_beeper: str | None = None
        self._beeper_at: float | None = None
        self.last_test: str | None = None
        self.awaiting_test_start = False
        self._test_result_at_start: str | None = None
        self._test_at: float | None = None

    def remember(self, command_name: str, reading: UpsReading | None) -> None:
        now = self._clock()
        if command_name in BEEPER_COMMAND_TO_STATUS:
            self.pending_beeper = BEEPER_COMMAND_TO_STATUS[command_name]
            self._beeper_at = now
            return
        remembered = remember_test_command(command_name, self.last_test)
        if command_name in START_TO_TEST:
            self.last_test = remembered
            self.awaiting_test_start = True
            self._test_result_at_start = reading.test_result if reading else None
            self._test_at = now
            return
        if command_name in STOP_COMMANDS:
            self._clear_test()

    def reconcile(self, reading: UpsReading | None) -> None:
        now = self._clock()
        self._reconcile_beeper(reading, now)
        self._reconcile_test(reading, now)

    def apply_to_reading(self, reading: UpsReading | None) -> UpsReading | None:
        if reading is None:
            return None
        updates: dict[str, object] = {}
        if self.pending_beeper:
            updates["beeper_status"] = self.pending_beeper
        if self.shows_test_running(reading):
            updates["test_result"] = TEST_IN_PROGRESS
        if not updates:
            return reading
        return replace(reading, **updates)

    def shows_test_running(self, reading: UpsReading | None) -> bool:
        if self.last_test is None:
            return False
        if self.awaiting_test_start:
            return True
        return bool(reading and reading.test_result == TEST_IN_PROGRESS)

    def _reconcile_beeper(self, reading: UpsReading | None, now: float) -> None:
        if self.pending_beeper is None:
            return
        if reading and reading.beeper_status == self.pending_beeper:
            self.pending_beeper = None
            self._beeper_at = None
            return
        if self._beeper_at is not None and now - self._beeper_at >= BEEPER_HOLD_SEC:
            self.pending_beeper = None
            self._beeper_at = None

    def _reconcile_test(self, reading: UpsReading | None, now: float) -> None:
        if self.last_test is None:
            return
        result = reading.test_result if reading else None
        if result == TEST_IN_PROGRESS:
            self.awaiting_test_start = False
            return
        if self.awaiting_test_start:
            finished_unseen = (
                result in COMPLETED_TEST_RESULTS
                and result != self._test_result_at_start
            )
            timed_out = (
                self._test_at is not None
                and now - self._test_at >= UNCONFIRMED_TEST_SEC
            )
            if finished_unseen or timed_out:
                self._clear_test()
            return
        self._clear_test()

    def _clear_test(self) -> None:
        self.last_test = None
        self.awaiting_test_start = False
        self._test_result_at_start = None
        self._test_at = None


def _monotonic() -> float:
    import time

    return time.monotonic()
