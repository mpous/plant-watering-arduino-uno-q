#!/usr/bin/env python3
"""AI Plant Monitor - Flask entry point (runs on the UNO Q Linux/MPU side).

Serves a dashboard on :5001 with live sensors, camera feed, manual relay
control, Edge Impulse data ingestion (image + sensor row per sample), and
on-device inference.
"""

import os
import sys

# edge_impulse_linux pulls in six/pyaudio at import time - mock first.
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from app.mock_dependencies import apply_mocks  # noqa: E402

apply_mocks()

from flask import Flask, Response, jsonify, render_template, request  # noqa: E402

from app import bridge_link, ingestion, sensors  # noqa: E402
from app.camera import Camera  # noqa: E402
from app.inference import InferenceEngine  # noqa: E402

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
MODELS_DIR = os.path.join(BASE_DIR, "models")

app = Flask(__name__, template_folder=os.path.join(BASE_DIR, "app", "templates"))

camera = Camera()
engine = InferenceEngine(MODELS_DIR)


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/api/sensors")
def api_sensors():
    return jsonify(sensors.read())


@app.route("/video_feed")
def video_feed():
    return Response(
        camera.mjpeg_generator(),
        mimetype="multipart/x-mixed-replace; boundary=frame",
    )


@app.route("/api/relay", methods=["POST"])
def api_relay():
    state = bool((request.get_json(silent=True) or {}).get("state"))
    ok = bridge_link.set_relay(state)
    return jsonify({"ok": ok, "state": state})


@app.route("/api/apikey", methods=["POST"])
def api_apikey():
    data = request.get_json(silent=True) or {}
    ingestion.set_api_key(data.get("key"))
    if "hmac_key" in data:
        ingestion.set_hmac_key(data.get("hmac_key"))
    return jsonify({"ok": ingestion.has_key()})


@app.route("/api/calibration", methods=["GET", "POST"])
def api_calibration():
    if request.method == "POST":
        data = request.get_json(silent=True) or {}
        try:
            sensors.set_calibration(data["air"], data["water"])
        except (KeyError, ValueError, TypeError):
            return jsonify({"ok": False, "error": "air and water must be integers"}), 400
    return jsonify({"ok": True, **sensors.get_calibration()})


@app.route("/api/sample", methods=["POST"])
def api_sample():
    data = request.get_json(silent=True) or {}
    label = (data.get("label") or "").strip()
    split = data.get("split", "training")
    if not label:
        return jsonify({"ok": False, "error": "label is required"}), 400
    if not ingestion.has_key():
        return jsonify({"ok": False, "error": "set an Edge Impulse API key first"}), 400

    sample_id = ingestion.new_sample_id()
    jpeg = camera.read_jpeg()
    values = sensors.feature_vector()

    img_ok, img_msg = ingestion.upload_image(label, jpeg, sample_id, split)
    row_ok, row_msg = ingestion.upload_sensor_row(
        label, sensors.FEATURE_AXES, values, sample_id,
        image_name=f"{label}.{sample_id}.jpg", split=split,
    )
    return jsonify({
        "ok": img_ok and row_ok,
        "sample_id": sample_id,
        "label": label,
        "split": split,
        "values": dict(zip([a[0] for a in sensors.FEATURE_AXES], values)),
        "image": {"ok": img_ok, "msg": img_msg},
        "sensor": {"ok": row_ok, "msg": row_msg},
    })


@app.route("/api/models")
def api_models():
    return jsonify(engine.status())


@app.route("/api/inference/load", methods=["POST"])
def api_inference_load():
    name = (request.get_json(silent=True) or {}).get("name")
    if not name:
        return jsonify({"ok": False, "error": "name is required"}), 400
    ok, msg = engine.load(name)
    return jsonify({"ok": ok, "msg": msg, **engine.status()})


@app.route("/api/inference/run", methods=["POST"])
def api_inference_run():
    frame = camera.read_frame() if engine.is_image else None
    feats = None if engine.is_image else sensors.feature_vector()
    ok, result = engine.run(frame_bgr=frame, features=feats)
    if not ok:
        return jsonify({"ok": False, "error": result}), 400
    return jsonify({"ok": True, "result": result})


@app.route("/api/status")
def api_status():
    return jsonify({
        "api_key_set": ingestion.has_key(),
        "inference": engine.status(),
        "calibration": sensors.get_calibration(),
    })


def main():
    bridge_link.init()
    app.run(host="0.0.0.0", port=5001, threaded=True)


if __name__ == "__main__":
    main()
