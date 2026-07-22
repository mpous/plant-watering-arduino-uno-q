"""Sensor aggregation + soil-moisture calibration.

Raw sensor values arrive from the MCU via bridge_link. The capacitive soil
sensor is reported as a raw ADC reading; we convert it to a percentage using
two calibration points (reading in dry air vs. fully in water). Those points
depend on ADC resolution / supply voltage, so they are user-adjustable from the
UI. Defaults follow the CircuitSchools v1.2 write-up (10-bit ADC) and should be
re-calibrated on the UNO Q.
"""

from . import bridge_link

# Edge Impulse feature order - MUST match the axes used at ingestion time.
FEATURE_AXES = [
    ("light", "lux"),
    ("temperature", "Cel"),
    ("humidity", "%"),
    ("soil", "%"),
]

_cal = {"air": 616, "water": 335}


def set_calibration(air, water):
    _cal["air"] = int(air)
    _cal["water"] = int(water)


def get_calibration():
    return dict(_cal)


def _soil_percent(raw):
    if raw is None:
        return None
    air, water = _cal["air"], _cal["water"]
    if air == water:
        return None
    pct = (air - raw) * 100.0 / (air - water)
    return int(max(0, min(100, round(pct))))


def read():
    d = bridge_link.get_latest()
    return {
        "temperature": d.get("temperature"),
        "humidity": d.get("humidity"),
        "lux": d.get("lux"),
        "ir": d.get("ir"),
        "soil_raw": d.get("soil_raw"),
        "soil_percent": _soil_percent(d.get("soil_raw")),
        "relay": d.get("relay", 0),
        "connected": d.get("connected", False),
        "mock": d.get("mock", False),
    }


def feature_vector():
    """Ordered numeric features matching FEATURE_AXES."""
    d = read()
    return [
        float(d["lux"] if d["lux"] is not None else 0),
        float(d["temperature"] if d["temperature"] is not None else 0),
        float(d["humidity"] if d["humidity"] is not None else 0),
        float(d["soil_percent"] if d["soil_percent"] is not None else 0),
    ]
