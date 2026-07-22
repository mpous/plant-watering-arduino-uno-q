"""Edge Impulse data ingestion.

Edge Impulse cannot fuse an image and scalar sensors into ONE training sample,
so each "take sample" uploads two correlated items sharing a label + sample_id:

  * the camera image  -> POST /api/{split}/files      (multipart)
  * the sensor row    -> POST /api/{split}/data        (data-acquisition JSON)

In EI Studio you then build the fusion model: an image (transfer-learning)
impulse whose embeddings feed a second impulse together with the scalar axes.

Auth is via the project API key (x-api-key), entered from the web UI. HMAC
signing is optional when using an API key; if no HMAC key is set we send the
64-zero placeholder signature.
"""

import hashlib
import hmac
import json
import time

import requests

INGESTION_URL = "https://ingestion.edgeimpulse.com"
_TIMEOUT = 30

_state = {"api_key": None, "hmac_key": ""}


def set_api_key(key):
    _state["api_key"] = key.strip() if key else None


def set_hmac_key(key):
    _state["hmac_key"] = (key or "").strip()


def has_key():
    return bool(_state["api_key"])


def new_sample_id():
    return str(int(time.time() * 1000))


def _sign(zero_sig_json: str) -> str:
    hk = _state.get("hmac_key") or ""
    if not hk:
        return "0" * 64
    return hmac.new(hk.encode(), zero_sig_json.encode(), hashlib.sha256).hexdigest()


def upload_image(label, jpeg_bytes, sample_id, split="training"):
    if not has_key():
        return False, "No API key set"
    fname = f"{label}.{sample_id}.jpg"
    headers = {
        "x-api-key": _state["api_key"],
        "x-label": label,
        "x-metadata": json.dumps({"sample_id": sample_id}),
    }
    files = {"data": (fname, jpeg_bytes, "image/jpeg")}
    try:
        r = requests.post(
            f"{INGESTION_URL}/api/{split}/files",
            headers=headers, files=files, timeout=_TIMEOUT,
        )
        return r.ok, f"{r.status_code} {r.text[:200]}"
    except Exception as exc:  # noqa: BLE001
        return False, f"image upload error: {exc}"


def upload_sensor_row(label, axes, values, sample_id, image_name=None, split="training"):
    """axes: list of (name, units). values: list of floats (same order)."""
    if not has_key():
        return False, "No API key set"

    body = {
        "protected": {"ver": "v1", "alg": "HS256", "iat": int(time.time())},
        "signature": "0" * 64,
        "payload": {
            "device_name": "uno-q-plant",
            "device_type": "ARDUINO_UNO_Q",
            "interval_ms": 1000,
            "sensors": [{"name": n, "units": u} for (n, u) in axes],
            "values": [values],
        },
    }
    zero_sig_json = json.dumps(body)
    body["signature"] = _sign(zero_sig_json)
    data = json.dumps(body)

    headers = {
        "x-api-key": _state["api_key"],
        "x-file-name": f"{label}.{sample_id}.json",
        "x-label": label,
        "Content-Type": "application/json",
        "x-metadata": json.dumps(
            {"sample_id": sample_id, **({"image": image_name} if image_name else {})}
        ),
    }
    try:
        r = requests.post(
            f"{INGESTION_URL}/api/{split}/data",
            headers=headers, data=data, timeout=_TIMEOUT,
        )
        return r.ok, f"{r.status_code} {r.text[:200]}"
    except Exception as exc:  # noqa: BLE001
        return False, f"sensor upload error: {exc}"
