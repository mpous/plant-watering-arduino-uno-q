"""Camera capture for the UNO Q (V4L2) with off-device fallback.

On the UNO Q the external USB camera's RGB stream is typically /dev/video2
(video0/1 are the Qualcomm Venus encoder/decoder, not cameras). Off-device we
fall back to whatever OpenCV finds, and to a placeholder frame if nothing opens.
"""

import sys
import threading
import time

import cv2
import numpy as np

_IS_LINUX = sys.platform.startswith("linux")
_DEFAULT_INDEX = 2 if _IS_LINUX else 0


class Camera:
    def __init__(self, index=None, width=640, height=480):
        self.index = _DEFAULT_INDEX if index is None else index
        self.width = width
        self.height = height
        self.cap = None
        self.lock = threading.Lock()

    def _backend(self):
        return cv2.CAP_V4L2 if _IS_LINUX else cv2.CAP_ANY

    def _ensure_open(self):
        if self.cap is not None and self.cap.isOpened():
            return True
        try:
            cap = cv2.VideoCapture(self.index, self._backend())
            if _IS_LINUX:
                cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))
            cap.set(cv2.CAP_PROP_FRAME_WIDTH, self.width)
            cap.set(cv2.CAP_PROP_FRAME_HEIGHT, self.height)
            self.cap = cap
        except Exception as exc:  # noqa: BLE001
            print(f"[camera] open failed on index {self.index}: {exc}")
            self.cap = None
            return False
        return self.cap.isOpened()

    def read_frame(self):
        """Return the latest BGR frame (numpy array) or None."""
        with self.lock:
            if not self._ensure_open():
                return None
            ok, frame = self.cap.read()
            return frame if ok and frame is not None else None

    def read_jpeg(self, quality=80):
        frame = self.read_frame()
        if frame is None:
            frame = self._placeholder()
        ok, buf = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, quality])
        return buf.tobytes() if ok else b""

    def _placeholder(self):
        img = np.zeros((self.height, self.width, 3), dtype=np.uint8)
        cv2.putText(
            img, "No camera", (self.width // 2 - 90, self.height // 2),
            cv2.FONT_HERSHEY_SIMPLEX, 1.0, (255, 255, 255), 2,
        )
        return img

    def mjpeg_generator(self, fps=15):
        delay = 1.0 / max(1, fps)
        while True:
            jpeg = self.read_jpeg()
            yield (
                b"--frame\r\nContent-Type: image/jpeg\r\n\r\n" + jpeg + b"\r\n"
            )
            time.sleep(delay)

    def release(self):
        with self.lock:
            if self.cap is not None:
                self.cap.release()
                self.cap = None
