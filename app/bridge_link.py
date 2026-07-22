"""Link to the MCU over the Arduino Bridge.

The MCU streams sensor readings via Bridge.notify("sensors", "<csv>") once per
second; we cache the latest values. Relay commands go the other way via
Bridge.notify("set_relay", 0|1).

If the Bridge (or the arduino runtime) isn't available - e.g. when developing
off-device - we fall back to a mock thread that emits plausible values so the
web UI still works.
"""

import threading
import time
import random

_lock = threading.Lock()
_latest = {
    "temperature": None,
    "humidity": None,
    "lux": None,
    "ir": None,
    "soil_raw": None,
    "relay": 0,
    "connected": False,
    "mock": False,
}

_bridge = None


def _store_csv(payload):
    """Parse 'temp,hum,lux,ir,soil,relay' from the MCU."""
    try:
        parts = str(payload).split(",")
        temp, hum, lux, ir, soil, relay = parts[:6]
        with _lock:
            _latest.update(
                temperature=float(temp),
                humidity=float(hum),
                lux=int(float(lux)),
                ir=int(float(ir)),
                soil_raw=int(float(soil)),
                relay=int(float(relay)),
                connected=True,
            )
    except Exception as exc:  # noqa: BLE001
        print(f"[bridge] failed to parse sensor payload {payload!r}: {exc}")


def _start_mock():
    _latest["mock"] = True

    def run():
        soil = 700
        while True:
            with _lock:
                _latest.update(
                    temperature=round(21 + random.uniform(-1.5, 1.5), 2),
                    humidity=round(45 + random.uniform(-5, 5), 2),
                    lux=int(300 + random.uniform(-80, 120)),
                    ir=int(120 + random.uniform(-30, 30)),
                    soil_raw=soil,
                    connected=False,
                )
            soil += random.randint(-6, 4)
            soil = max(340, min(620, soil))
            time.sleep(1.0)

    threading.Thread(target=run, daemon=True).start()


def init():
    """Connect to the Bridge, or start the mock feed if unavailable."""
    global _bridge
    try:
        from arduino.bridge import Bridge

        _bridge = Bridge()
        _bridge.on_notify("sensors")(_store_csv)
        print("[bridge] connected to MCU; listening for 'sensors'")
    except Exception as exc:  # noqa: BLE001
        print(f"[bridge] unavailable ({exc}); starting mock sensor feed")
        _bridge = None
        _start_mock()


def get_latest():
    with _lock:
        return dict(_latest)


def set_relay(state: bool) -> bool:
    """Command the latch relay on/off. Returns True if the command was sent."""
    on = 1 if state else 0
    if _bridge is not None:
        try:
            _bridge.notify("set_relay", on)
            return True
        except Exception as exc:  # noqa: BLE001
            print(f"[bridge] set_relay failed: {exc}")
            return False
    # Mock mode: reflect the request locally.
    with _lock:
        _latest["relay"] = on
    return True
