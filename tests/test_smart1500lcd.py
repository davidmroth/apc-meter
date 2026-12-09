from apc_meter.smart1500lcd import (
    REPORT_ACTIVE_POWER,
    REPORT_BATTERY_PERCENT,
    REPORT_BATTERY_VOLTAGE,
    REPORT_INPUT_VOLTAGE,
    REPORT_LOAD_PERCENT,
    REPORT_OUTPUT_VOLTAGE,
    REPORT_RUNTIME_SECONDS,
    decode_smart1500lcd_reports,
)


def test_it_decodes_probed_smart1500lcd_feature_reports_as_watts_not_scaled_to_zero():
    # Live probe: ActivePower report 0x47 payload 0x36 0x00 -> 54 W (NUT printed 0.0).
    reports = {
        REPORT_ACTIVE_POWER: bytes([0x47, 0x36, 0x00]),
        REPORT_LOAD_PERCENT: bytes([0x1E, 0x05]),
        REPORT_BATTERY_PERCENT: bytes([0x34, 0x64]),
        REPORT_RUNTIME_SECONDS: bytes([0x35, 0xC6, 0x0C]),
        REPORT_INPUT_VOLTAGE: bytes([0x18, 0xCB, 0x04]),
        REPORT_OUTPUT_VOLTAGE: bytes([0x1B, 0xCA, 0x04]),
        REPORT_BATTERY_VOLTAGE: bytes([0x20, 0x01, 0x01]),
    }

    snapshot = decode_smart1500lcd_reports(reports)

    assert snapshot.load_watts == 54.0
    assert snapshot.load_percent == 5.0
    assert snapshot.battery_percent == 100.0
    assert snapshot.runtime_seconds == 3270
    assert snapshot.input_voltage == 122.7
    assert snapshot.output_voltage == 122.6
    assert snapshot.battery_voltage == 25.7


def test_it_accepts_payloads_without_a_leading_report_id_byte():
    snapshot = decode_smart1500lcd_reports({REPORT_ACTIVE_POWER: bytes([0x20, 0x01])})
    assert snapshot.load_watts == 288.0


def test_zero_watts_with_alive_battery_looks_like_glitch():
    from apc_meter.smart1500lcd import Smart1500LcdSnapshot, looks_like_zero_load_glitch

    snap = Smart1500LcdSnapshot(
        load_watts=0.0,
        load_percent=0.0,
        battery_percent=100.0,
        runtime_seconds=3000,
        input_voltage=120.0,
        output_voltage=120.0,
        battery_voltage=25.0,
        battery_voltage_nominal=24.0,
        apparent_power_nominal_va=1500.0,
    )
    assert looks_like_zero_load_glitch(snap) is True


def test_zero_watts_with_nonzero_load_percent_looks_like_glitch():
    from apc_meter.smart1500lcd import Smart1500LcdSnapshot, looks_like_zero_load_glitch

    snap = Smart1500LcdSnapshot(
        load_watts=0.0,
        load_percent=12.0,
        battery_percent=100.0,
        runtime_seconds=3000,
        input_voltage=120.0,
        output_voltage=120.0,
        battery_voltage=25.0,
        battery_voltage_nominal=24.0,
        apparent_power_nominal_va=1500.0,
    )
    assert looks_like_zero_load_glitch(snap) is True
