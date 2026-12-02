"""Read video frames and their real timestamps (PyAV), and check that the frame timing is clean.

The detector relies on timing: a dropped or repeated frame shifts the blink phase, so the container's
presentation timestamps are used instead of assuming a constant frame rate.
"""
from __future__ import annotations

from typing import Iterator

import av
import numpy as np


def timestamps(path) -> np.ndarray:
    """Presentation time of every frame (s from the first frame), read without decoding."""
    with av.open(str(path)) as c:
        s = c.streams.video[0]
        pts = sorted(p.pts for p in c.demux(s) if p.pts is not None)
        t = np.array(pts, np.float64) * float(s.time_base)
    return t - t[0]


def frame_rate(t: np.ndarray) -> float:
    return (len(t) - 1) / (t[-1] - t[0])


def gaps(t: np.ndarray) -> list[tuple[int, float]]:
    """Frames followed by a gap longer than 1.5 frame periods: (index, gap in ms)."""
    dt = np.diff(t)
    return [(int(i), round(float(d) * 1000, 1)) for i, d in enumerate(dt) if d > 1.5 / frame_rate(t)]


def gray_frames(path, start: int = 0, stop: int | None = None) -> Iterator[tuple[int, np.ndarray]]:
    """Yield (index, grayscale uint8 frame) for frames start..stop-1, in presentation order."""
    with av.open(str(path)) as c:
        s = c.streams.video[0]
        s.thread_type = "AUTO"
        last = None
        for i, frame in enumerate(c.decode(s)):
            if last is not None and frame.pts is not None and frame.pts < last:
                raise RuntimeError("frames out of order (B-frames?); re-encode without B-frames")
            last = frame.pts
            if i < start:
                continue
            if stop is not None and i >= stop:
                break
            yield i, frame.to_ndarray(format="gray")
