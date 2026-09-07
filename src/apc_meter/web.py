from __future__ import annotations

import logging
import os
import threading
import time
from collections import deque
from pathlib import Path

from flask import Flask, jsonify, render_template, request

from apc_meter.battery_runtime import OnBatteryRuntime, idle_on_battery_runtime
from apc_meter.commander import UpsCommander
from apc_meter.commands import explain_mains_transfer
from apc_meter.device import resolve_ups_name
from apc_meter.exceptions import UpsCommandNotAllowed, UpsError
from apc_meter.nut_client import NutCommandGateway, NutQueryClient, NutTcpTransport
from apc_meter.poller import ReadingPoller, Sample
from apc_meter.reader import NutUpsReader

logger = logging.getLogger(__name__)


def env_text(name: str, default: str) -> str:
    raw = os.environ.get(name)
    if raw is None or raw.strip() == "":
        return default
    return raw.strip()


def env_int(name: str, default: int) -> int:
    return int(env_text(name, str(default)))


def env_float(name: str, default: float) -> float:
    return float(env_text(name, str(default)))


def create_app(poller: ReadingPoller, commander: UpsCommander | None = None) -> Flask:
    template_dir = Path(__file__).with_name("templates")
    app = Flask(__name__, template_folder=str(template_dir))

    @app.get("/favicon.ico")
    def favicon():
        return ("", 204)

    @app.get("/")
    def home():
        latest = poller.latest()
        title = "APC UPS"
        if latest and latest.reading:
            title = latest.reading.identity.display_name()
        return render_template("index.html", title=title)

    @app.get("/data")
    def data():
        latest = poller.latest()
        reading = latest.reading if latest else None
        payload = serialize_history(
            poller.samples(),
            latest,
            poller.on_battery_runtime(),
        )
        payload["mains_transfer"] = explain_mains_transfer(reading).to_public_dict()
        payload.update(_command_payload(commander, reading))
        return jsonify(payload)

    @app.post("/command")
    def command():
        if commander is None:
            return jsonify({"error": "commands are not configured"}), 501
        payload = request.get_json(silent=True) or {}
        name = payload.get("name")
        latest = poller.latest()
        reading = latest.reading if latest else None
        try:
            accepted = commander.run(name, reading)
        except UpsCommandNotAllowed as exc:
            return jsonify({"error": str(exc)}), 400
        except UpsError as exc:
            return jsonify({"error": str(exc)}), 502
        return jsonify({"accepted": True, "name": accepted.name, "label": accepted.label})

    return app


def serialize_history(
    samples: list[Sample],
    latest: Sample | None,
    runtime: OnBatteryRuntime | None = None,
) -> dict[str, object]:
    reading = latest.reading if latest else None
    payload = reading.to_public_dict() if reading else _empty_reading()
    resolved = runtime or idle_on_battery_runtime(
        reading.runtime_seconds if reading else None
    )
    payload.update(
        {
            "current_battery_percent": reading.battery_percent if reading else None,
            "current_load_percent": reading.load_percent if reading else None,
            "last_error": latest.error if latest else None,
            "on_battery_runtime": resolved.to_public_dict(),
            "timestamps": [sample.observed_at for sample in samples],
            "battery_percents": [
                sample.reading.battery_percent if sample.reading else None
                for sample in samples
            ],
            "load_percents": [
                sample.reading.load_percent if sample.reading else None
                for sample in samples
            ],
        }
    )
    return payload


def _command_payload(
    commander: UpsCommander | None,
    reading,
) -> dict[str, object]:
    if commander is None:
        return {"commands": [], "command_error": None}
    try:
        commands = [command.to_public_dict() for command in commander.available(reading)]
        return {"commands": commands, "command_error": None}
    except UpsError as exc:
        return {"commands": [], "command_error": str(exc)}


def _empty_reading() -> dict[str, object]:
    return {
        "observed_at": None,
        "manufacturer": None,
        "model": None,
        "serial": None,
        "display_name": "APC UPS",
        "status": "Unavailable",
        "status_tokens": [],
        "on_mains": False,
        "on_battery": False,
        "charging": False,
        "low_battery": False,
        "battery_percent": None,
        "runtime_seconds": None,
        "on_battery_runtime": idle_on_battery_runtime().to_public_dict(),
        "load_percent": None,
        "load_watts": None,
        "input_voltage": None,
        "output_voltage": None,
        "battery_voltage": None,
        "temperature_c": None,
        "input_transfer_reason": None,
        "input_transfer_low": None,
        "input_transfer_high": None,
        "input_sensitivity": None,
        "beeper_status": None,
        "test_result": None,
    }


def build_runtime() -> tuple[ReadingPoller, UpsCommander]:
    transport = NutTcpTransport(
        host=env_text("APC_METER_NUT_HOST", "127.0.0.1"),
        port=env_int("APC_METER_NUT_PORT", 3493),
        timeout_sec=env_float("APC_METER_NUT_TIMEOUT_SEC", 5.0),
    )
    query_client = NutQueryClient(transport)
    configured_name = os.environ.get("APC_METER_UPS_NAME")
    reader = NutUpsReader(
        client=query_client,
        clock=time.time,
        configured_name=configured_name,
    )
    poller = ReadingPoller(
        reader=reader,
        clock=time.time,
        history=deque(maxlen=env_int("APC_METER_HISTORY", 60)),
        interval_sec=env_float("APC_METER_INTERVAL_SEC", 5.0),
        sleeper=time.sleep,
    )
    commander = UpsCommander(
        port=NutCommandGateway(
            transport=transport,
            username=env_text("APC_METER_NUT_USERNAME", "controller"),
            password=env_text("APC_METER_NUT_PASSWORD", "controllerpass"),
        ),
        resolve_name=lambda: resolve_ups_name(query_client, configured_name),
    )
    return poller, commander


def build_poller() -> ReadingPoller:
    poller, _commander = build_runtime()
    return poller


def main() -> None:
    logging.basicConfig(
        level=env_text("LOG_LEVEL", "INFO"),
        format="%(asctime)s - %(levelname)s - %(message)s",
    )
    poller, commander = build_runtime()
    thread = threading.Thread(target=poller.run_forever, daemon=True)
    thread.start()
    app = create_app(poller, commander)
    port = env_int("APC_METER_PORT", 5001)
    logger.info("APC meter listening on 0.0.0.0:%s", port)
    app.run(host="0.0.0.0", port=port)


if __name__ == "__main__":
    main()
