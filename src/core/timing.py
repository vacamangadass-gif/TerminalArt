"""Convert source presentation intervals into a constant-rate frame stream."""

from collections.abc import Iterable, Iterator
from dataclasses import dataclass
import math

import numpy as np


@dataclass(slots=True)
class TimedFrame:
    pixels: np.ndarray
    timestamp: float
    duration: float

    @property
    def end(self) -> float:
        return self.timestamp + self.duration


@dataclass(slots=True)
class FrameSample:
    frame: TimedFrame
    index: int
    repeat: int


def sample_frames(frames: Iterable[TimedFrame], fps: float) -> Iterator[FrameSample]:
    if not math.isfinite(fps) or fps <= 0:
        raise ValueError("帧率必须是有限的正数")
    index = 0
    for frame in frames:
        # Sample the frame visible at every output tick. A small tolerance avoids a
        # spurious extra tick when floating-point addition lands just past a boundary.
        end = max(1, math.ceil(frame.end * fps - 1e-7))
        if end > index:
            yield FrameSample(frame, index, end - index)
            index = end
