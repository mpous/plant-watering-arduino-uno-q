"""Mocks for optional/heavy deps pulled in by edge_impulse_linux.

edge_impulse_linux imports `six` and `pyaudio` at module load; on the UNO Q
(and dev machines) pyaudio is usually absent and unnecessary for image/sensor
inference. Call apply_mocks() BEFORE importing edge_impulse_linux.
"""

import sys
import builtins


def apply_mocks():
    class MockSixMovesQueue:
        Queue = None

    class MockSixMoves:
        queue = MockSixMovesQueue()

    class MockSix:
        moves = MockSixMoves()

    sys.modules.setdefault("six", MockSix())
    sys.modules.setdefault("six.moves", MockSixMoves())
    sys.modules.setdefault("six.moves.queue", MockSixMovesQueue())

    class MockPyAudio:
        pass

    sys.modules.setdefault("pyaudio", MockPyAudio())
    builtins.pyaudio = MockPyAudio()
