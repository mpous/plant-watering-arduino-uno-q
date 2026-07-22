"""On-device Edge Impulse inference.

Drop exported .eim models into ../models. A model is either:
  * image  - classified against the current camera frame, or
  * sensor  - classified against the current scalar feature vector.

The type is detected from model_parameters. edge_impulse_linux is imported
lazily so the app still boots off-device (where the runner isn't installed);
in that case inference is reported as unavailable.
"""

import glob
import os
import threading


class InferenceEngine:
    def __init__(self, models_dir):
        self.models_dir = models_dir
        self.lock = threading.Lock()
        self.runner = None
        self.model_name = None
        self.model_info = None
        self.is_image = False

    def list_models(self):
        os.makedirs(self.models_dir, exist_ok=True)
        return sorted(
            os.path.basename(p) for p in glob.glob(os.path.join(self.models_dir, "*.eim"))
        )

    def status(self):
        return {
            "loaded": self.model_name,
            "is_image": self.is_image,
            "available": self.list_models(),
        }

    def load(self, name):
        path = os.path.join(self.models_dir, name)
        if not os.path.isfile(path):
            return False, f"model not found: {name}"

        with self.lock:
            self._stop_locked()
            try:
                from edge_impulse_linux.runner import ImpulseRunner

                # Probe the model to learn its type.
                probe = ImpulseRunner(path)
                info = probe.init()
                params = info.get("model_parameters", {})
                is_image = int(params.get("image_input_width", 0) or 0) > 0
                probe.stop()

                if is_image:
                    from edge_impulse_linux.image import ImageImpulseRunner

                    self.runner = ImageImpulseRunner(path)
                else:
                    self.runner = ImpulseRunner(path)

                self.model_info = self.runner.init()
                self.model_name = name
                self.is_image = is_image
                return True, f"loaded {name} ({'image' if is_image else 'sensor'})"
            except Exception as exc:  # noqa: BLE001
                self._stop_locked()
                return False, f"failed to load {name}: {exc}"

    def _stop_locked(self):
        if self.runner is not None:
            try:
                self.runner.stop()
            except Exception:  # noqa: BLE001
                pass
        self.runner = None
        self.model_name = None
        self.model_info = None
        self.is_image = False

    def run(self, frame_bgr=None, features=None):
        """Classify with the loaded model. Returns (ok, result_dict|error)."""
        with self.lock:
            if self.runner is None:
                return False, "no model loaded"
            try:
                if self.is_image:
                    if frame_bgr is None:
                        return False, "image model needs a camera frame"
                    import cv2

                    rgb = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2RGB)
                    feats, _ = self.runner.get_features_from_image(rgb)
                    res = self.runner.classify(feats)
                else:
                    if features is None:
                        return False, "sensor model needs a feature vector"
                    res = self.runner.classify(features)
                return True, _parse_result(res)
            except Exception as exc:  # noqa: BLE001
                return False, f"inference error: {exc}"

    def release(self):
        with self.lock:
            self._stop_locked()


def _parse_result(res):
    """Normalise an EI result into {classification: {..}, bounding_boxes: [..], top: (label, score)}."""
    out = {"classification": {}, "bounding_boxes": [], "top": None}
    result = res.get("result", {}) if isinstance(res, dict) else {}

    if "classification" in result:
        out["classification"] = {k: float(v) for k, v in result["classification"].items()}

    if "bounding_boxes" in result:
        out["bounding_boxes"] = [
            {
                "label": b.get("label"),
                "value": float(b.get("value", 0)),
                "x": b.get("x"), "y": b.get("y"),
                "width": b.get("width"), "height": b.get("height"),
            }
            for b in result["bounding_boxes"]
        ]

    # Best label across whichever output the model produced.
    if out["classification"]:
        label = max(out["classification"], key=out["classification"].get)
        out["top"] = {"label": label, "score": out["classification"][label]}
    elif out["bounding_boxes"]:
        best = max(out["bounding_boxes"], key=lambda b: b["value"])
        out["top"] = {"label": best["label"], "score": best["value"]}

    return out
