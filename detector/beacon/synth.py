"""Synthetic test clips: a textured ground filmed by a swaying camera, with one blinking LED.

Used by the tests and the encoder study, so the detector can be checked without real footage.
The LED's true position is returned in reference-frame (middle frame) coordinates, the frame the
detector reports in.
"""
from __future__ import annotations

from fractions import Fraction

import av
import cv2
import numpy as np

from .codes import Waveform


def ground_texture(h: int, w: int, rng) -> np.ndarray:
    """Multi-scale noise texture (40-200 DN): gives ORB plenty of features, like grass or gravel."""
    tex = sum(cv2.GaussianBlur(rng.normal(size=(h, w)).astype(np.float32), (0, 0), s) * s for s in (1, 3, 10, 30))
    tex = (tex - tex.min()) / (tex.max() - tex.min())
    return (40 + 160 * tex).astype(np.float32)


def sway(k: int, fps: float, size, amp_px: float) -> np.ndarray:
    """Ground -> frame homography for frame k: hand-like sway (slow drifts plus a small rotation)."""
    t = k / fps
    w, h = size
    dx = amp_px * (np.sin(2 * np.pi * 0.27 * t) + 0.5 * np.sin(2 * np.pi * 0.61 * t + 1.0))
    dy = amp_px * (np.cos(2 * np.pi * 0.21 * t) + 0.5 * np.sin(2 * np.pi * 0.47 * t))
    a = np.radians(1.0) * np.sin(2 * np.pi * 0.17 * t)
    c, s = np.cos(a), np.sin(a)
    R = np.array([[c, -s, (1 - c) * w / 2 + s * h / 2], [s, c, -s * w / 2 + (1 - c) * h / 2], [0, 0, 1]])
    T = np.array([[1, 0, dx - amp_px * 2], [0, 1, dy - amp_px * 2], [0, 0, 1]])   # margin offset
    return R @ T


def make_clip(path, wave: Waveform, seconds: float = 6.0, fps: int = 100, size=(640, 400), led_xy=(320, 200),
              amp: float = 12.0, led_sigma: float = 0.8, sway_px: float = 20.0, noise: float = 2.0,
              exposure_s: float = 0.004, codec: str = "ffv1", options: dict | None = None,
              bit_rate: float | None = None, seed: int = 0):
    """Write a clip to `path` and return the LED's (x, y) in the middle frame.

    amp: the LED's on-off step at its core pixel (DN), before noise and compression.
    codec: any PyAV encoder ('ffv1' lossless, 'mjpeg', 'libx264', ...); options and bit_rate go to it."""
    rng = np.random.default_rng(seed)
    w, h = size
    margin = int(4 * sway_px) + 8
    ground = ground_texture(h + 2 * margin, w + 2 * margin, rng)
    led_ground = np.array([led_xy[0] + 2 * sway_px, led_xy[1] + 2 * sway_px, 1.0])     # fixed point on the ground
    n = int(seconds * fps)
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)

    with av.open(str(path), "w") as out:
        st = out.add_stream(codec, rate=fps)
        st.width, st.height = w, h
        st.pix_fmt = {"mjpeg": "yuvj420p", "ffv1": "gray"}.get(codec, "yuv420p")
        st.options = options or {}
        if bit_rate:
            st.bit_rate = int(bit_rate)
        for k in range(n):
            M = sway(k, fps, size, sway_px)
            frame = cv2.warpPerspective(ground, M, (w, h), flags=cv2.INTER_LINEAR)
            u, v, s = M @ led_ground
            on = wave.exposure(k / fps, exposure_s)                  # share of the exposure the LED is on
            frame += amp * on * np.exp(-((xx - u / s) ** 2 + (yy - v / s) ** 2) / (2 * led_sigma ** 2))
            frame += rng.normal(scale=noise, size=frame.shape)
            img = np.clip(frame, 0, 255).astype(np.uint8)
            vf = av.VideoFrame.from_ndarray(img, format="gray").reformat(format=st.pix_fmt)
            vf.pts, vf.time_base = k, Fraction(1, fps)
            for pkt in st.encode(vf):
                out.mux(pkt)
        for pkt in st.encode():
            out.mux(pkt)

    u, v, s = sway(n // 2, fps, size, sway_px) @ led_ground           # LED in the reference frame
    return float(u / s), float(v / s)
