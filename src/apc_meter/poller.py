from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from typing import Callable, Protocol

from apc_meter.domain import UpsReading
from apc_meter.exceptions import UpsError
from apc_meter.reader import Clock, UpsReader


class Sleeper(Protocol):
    def __call__(self, seconds: float) -> None:
        """Block for the given number of seconds."""


@dataclass(frozen=True)
class Sample:
    observed_at: float
    reading: UpsReading | None
    error: str | None


class ReadingPoller:
    def __init__(
        self,
        reader: UpsReader,
        clock: Clock,
        history: deque[Sample],
        interval_sec: float,
        sleeper: Sleeper,
    ) -> None:
        self._reader = reader
        self._clock = clock
        self._history = history
        self._interval_sec = interval_sec
        self._sleeper = sleeper

    def tick(self) -> Sample:
        try:
            reading = self._reader.read()
            sample = Sample(observed_at=reading.observed_at, reading=reading, error=None)
        except UpsError as exc:
            sample = Sample(observed_at=self._clock(), reading=None, error=str(exc))
        self._history.append(sample)
        return sample

    def run_forever(self, should_continue: Callable[[], bool] | None = None) -> None:
        while should_continue() if should_continue else True:
            self.tick()
            self._sleeper(self._interval_sec)

    def latest(self) -> Sample | None:
        if not self._history:
            return None
        return self._history[-1]

    def samples(self) -> list[Sample]:
        return list(self._history)
