from apc_meter.control_intent import (
    BEEPER_HOLD_SEC,
    UNCONFIRMED_TEST_SEC,
    ControlIntent,
)
from apc_meter.controls import build_controls
from apc_meter.domain import ONLINE, UpsIdentity, UpsReading


ALL_SAFE = {
    "beeper.mute",
    "beeper.disable",
    "beeper.enable",
    "test.battery.start.quick",
    "test.battery.stop",
    "test.panel.start",
    "test.panel.stop",
}


class FakeClock:
    def __init__(self, now=0.0):
        self.now = now

    def __call__(self):
        return self.now


def reading(**overrides):
    values = dict(
        observed_at=1.0,
        identity=UpsIdentity("APC", "Back-UPS"),
        status_tokens=frozenset({ONLINE}),
        battery_percent=90.0,
        runtime_seconds=1800,
        load_percent=10.0,
        load_watts=60.0,
        input_voltage=120.0,
        output_voltage=120.0,
        battery_voltage=13.0,
        temperature_c=30.0,
        beeper_status="disabled",
        test_result="Aborted",
    )
    values.update(overrides)
    return UpsReading(**values)


def controls_for(intent, current):
    intent.reconcile(current)
    built = build_controls(intent.apply_to_reading(current), ALL_SAFE, intent.last_test)
    return {control.id: control for control in built}


def test_it_shows_beeper_on_immediately_after_enable():
    intent = ControlIntent(clock=FakeClock())
    current = reading(beeper_status="disabled")
    intent.remember("beeper.enable", current)
    beeper = controls_for(intent, current)["beeper"]
    assert beeper.on is True
    assert beeper.state_label == "On"
    assert beeper.command == "beeper.disable"


def test_it_clears_beeper_intent_when_reading_catches_up():
    clock = FakeClock()
    intent = ControlIntent(clock=clock)
    intent.remember("beeper.enable", reading(beeper_status="disabled"))
    later = reading(beeper_status="enabled")
    intent.reconcile(later)
    assert intent.pending_beeper is None
    assert controls_for(intent, later)["beeper"].on is True


def test_it_drops_stale_beeper_intent_after_hold():
    clock = FakeClock()
    intent = ControlIntent(clock=clock)
    intent.remember("beeper.enable", reading(beeper_status="disabled"))
    clock.now = BEEPER_HOLD_SEC
    stale = reading(beeper_status="disabled")
    intent.reconcile(stale)
    assert intent.pending_beeper is None
    assert controls_for(intent, stale)["beeper"].on is False


def test_it_shows_panel_test_on_before_nut_reports_in_progress():
    intent = ControlIntent(clock=FakeClock())
    current = reading(test_result="Aborted")
    intent.remember("test.panel.start", current)
    panel = controls_for(intent, current)["panel_test"]
    assert panel.on is True
    assert panel.state_label == "Running"
    assert panel.command == "test.panel.stop"


def test_it_keeps_panel_test_on_while_in_progress():
    clock = FakeClock()
    intent = ControlIntent(clock=clock)
    intent.remember("test.panel.start", reading(test_result="Aborted"))
    running = reading(test_result="In progress")
    panel = controls_for(intent, running)["panel_test"]
    assert panel.on is True
    clock.now = UNCONFIRMED_TEST_SEC + 1
    assert controls_for(intent, running)["panel_test"].on is True


def test_it_turns_panel_test_off_when_result_finishes():
    intent = ControlIntent(clock=FakeClock())
    intent.remember("test.panel.start", reading(test_result="Aborted"))
    controls_for(intent, reading(test_result="In progress"))
    done = reading(test_result="Done")
    assert controls_for(intent, done)["panel_test"].on is False
    assert intent.last_test is None


def test_it_does_not_treat_idle_aborted_as_a_finished_test():
    intent = ControlIntent(clock=FakeClock())
    intent.remember("test.panel.start", reading(test_result=None))
    assert controls_for(intent, reading(test_result="Aborted"))["panel_test"].on is True


def test_it_pulses_unconfirmed_test_off_after_timeout():
    clock = FakeClock()
    intent = ControlIntent(clock=clock)
    current = reading(test_result="Aborted")
    intent.remember("test.panel.start", current)
    clock.now = UNCONFIRMED_TEST_SEC
    assert controls_for(intent, current)["panel_test"].on is False


def test_it_stops_test_intent_on_stop_command():
    intent = ControlIntent(clock=FakeClock())
    current = reading(test_result="In progress")
    intent.remember("test.panel.start", reading(test_result="Aborted"))
    intent.remember("test.panel.stop", current)
    assert controls_for(intent, current)["panel_test"].on is False
