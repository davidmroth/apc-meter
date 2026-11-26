from __future__ import annotations

import logging
import os
import threading
import time
from collections import deque
from pathlib import Path
from typing import Sequence

from flask import Flask, jsonify, render_template, request

from energy_cost.service import EnergyService
from energy_cost.web import create_energy_blueprint
from apc_meter.battery_runtime import OnBatteryRuntime, idle_on_battery_runtime
from apc_meter.commander import UpsCommander
from apc_meter.commands import explain_mains_transfer
from apc_meter.device import resolve_ups_name
from apc_meter.energy import build_energy_service, energy_listener
from apc_meter.exceptions import UpsCommandNotAllowed, UpsError
from apc_meter.nut_client import NutCommandGateway, NutQueryClient, NutTcpTransport
from apc_meter.poller import ReadingPoller, Sample, SampleListener
from apc_meter.reader import NutUpsReader

logger = logging.getLogger(__name__)

APPLICATION_NAME = "UPS Monitor"
NO_DEVICE_LABEL = "No UPS detected"


def env_text(name: str, default: str) -> str:
    raw = os.environ.get(name)
    if raw is None or raw.strip() == "":
        return default
    return raw.strip()


def env_int(name: str, default: int) -> int:
    return int(env_text(name, str(default)))


def env_float(name: str, default: float) -> float:
    return float(env_text(name, str(default)))


def create_app(
    poller: ReadingPoller,
    energy: EnergyService,
    commander: UpsCommander | None = None,
) -> Flask:
    package_dir = Path(__file__).parent
    app = Flask(
        __name__,
        template_folder=str(package_dir / "templates"),
        static_folder=str(package_dir / "static"),
        static_url_path="/static",
    )
    app.register_blueprint(create_energy_blueprint(energy))

    @app.get("/favicon.ico")
    def favicon():
        return ("", 204)

    @app.get("/")
    def home():
        latest = poller.latest()
        device_name = NO_DEVICE_LABEL
        if latest and latest.reading:
            device_name = latest.reading.identity.display_name()
        return render_template(
            "index.html",
            title=APPLICATION_NAME,
            device_name=device_name,
        )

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
        return jsonify(
            {
                "accepted": True,
                "name": accepted.name,
                "label": accepted.label,
                "controls": [
                    control.to_public_dict()
                    for control in commander.controls(reading)
                ],
            }
        )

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
        return {"commands": [], "controls": [], "command_error": None}
    try:
        commands = [command.to_public_dict() for command in commander.available(reading)]
        controls = [control.to_public_dict() for control in commander.controls(reading)]
        return {"commands": commands, "controls": controls, "command_error": None}
    except UpsError as exc:
        return {"commands": [], "controls": [], "command_error": str(exc)}


def _empty_reading() -> dict[str, object]:
    return {
        "observed_at": None,
        "manufacturer": None,
        "model": None,
        "serial": None,
        "display_name": NO_DEVICE_LABEL,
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
        "load_source": None,
        "device_load_percent": None,
        "realpower_nominal": None,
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


def build_runtime(listeners: Sequence[SampleListener] = ()) -> tuple[ReadingPoller, UpsCommander]:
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
        listeners=listeners,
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


def main() -> None:
    logging.basicConfig(
        level=env_text("LOG_LEVEL", "INFO"),
        format="%(asctime)s - %(levelname)s - %(message)s",
    )
    energy = build_energy_service(os.environ, time.time)
    poller, commander = build_runtime(listeners=[energy_listener(energy)])
    energy.start_background_jobs()
    thread = threading.Thread(target=poller.run_forever, daemon=True)
    thread.start()
    app = create_app(poller, energy, commander)
    port = env_int("APC_METER_PORT", 5001)
    logger.info("APC meter listening on 0.0.0.0:%s", port)
    app.run(host="0.0.0.0", port=port)


if __name__ == "__main__":
    main()
