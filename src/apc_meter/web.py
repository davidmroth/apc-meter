from __future__ import annotations

import logging
import os
import threading
import time
from collections import deque
from pathlib import Path

from flask import Flask, jsonify, render_template

from apc_meter.nut_client import NutQueryClient, NutTcpTransport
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


def create_app(poller: ReadingPoller) -> Flask:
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
        return jsonify(serialize_history(poller.samples(), poller.latest()))

    return app


def serialize_history(samples: list[Sample], latest: Sample | None) -> dict[str, object]:
    reading = latest.reading if latest else None
    payload = reading.to_public_dict() if reading else _empty_reading()
    payload.update(
        {
            "current_battery_percent": reading.battery_percent if reading else None,
            "current_load_percent": reading.load_percent if reading else None,
            "last_error": latest.error if latest else None,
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
        "load_percent": None,
        "load_watts": None,
        "input_voltage": None,
        "output_voltage": None,
        "battery_voltage": None,
        "temperature_c": None,
    }


def build_poller() -> ReadingPoller:
    transport = NutTcpTransport(
        host=env_text("APC_METER_NUT_HOST", "127.0.0.1"),
        port=env_int("APC_METER_NUT_PORT", 3493),
        timeout_sec=env_float("APC_METER_NUT_TIMEOUT_SEC", 5.0),
    )
    reader = NutUpsReader(
        client=NutQueryClient(transport),
        clock=time.time,
        configured_name=os.environ.get("APC_METER_UPS_NAME"),
    )
    return ReadingPoller(
        reader=reader,
        clock=time.time,
        history=deque(maxlen=env_int("APC_METER_HISTORY", 60)),
        interval_sec=env_float("APC_METER_INTERVAL_SEC", 5.0),
        sleeper=time.sleep,
    )


def main() -> None:
    logging.basicConfig(
        level=env_text("LOG_LEVEL", "INFO"),
        format="%(asctime)s - %(levelname)s - %(message)s",
    )
    poller = build_poller()
    thread = threading.Thread(target=poller.run_forever, daemon=True)
    thread.start()
    app = create_app(poller)
    port = env_int("APC_METER_PORT", 5001)
    logger.info("APC meter listening on 0.0.0.0:%s", port)
    app.run(host="0.0.0.0", port=port)


if __name__ == "__main__":
    main()
