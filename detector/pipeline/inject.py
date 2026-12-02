"""Inject synthetic beacon LEDs with known parameters into a registered clip.

Two paths:

- **raw path** (`raw_frames`): the LED is drawn into every *raw* frame at the place the
  scene point lands (homography + cached flow, plus optional measured residual
  misregistration), so it sways exactly like a real object. The result can be
  re-encoded (`encode_decode`, PC encoders as proxies for the phone / MJPEG) and then
  stabilized again with `core.stabilize`. This is the realistic path: it includes
  interpolation, rounding to 8 bits and codec loss.
- **fast path** (`inject_stack`): the LED is added directly to an already stabilized,
  high-passed stack (in the reference frame). No codec loss; used for large training
  sets. Its fidelity against the raw path is checked by experiments/harness_check.py.

LED parameters (`LED`): position (reference px), amplitude (ON-OFF step at the core
pixel, DN, before high-pass/codec), PSF sigma, waveform (square wave: frequency, duty,
phase; or a binary ID code at a chip rate), and a per-channel weight vector in BGR
(the LED's colour as the camera's channels see it *before* compression; e.g. a red LED
on a phone ~ (0.05, 0.15, 1.0), a gray/white one (1,1,1), anything on a mono sensor
(1,1,1) applied to the single channel).
"""
from __future__ import annotations

import io
import os
from dataclasses import dataclass, field, asdict

import numpy as np
import torch

import core

COLORS = {
    "gray": (1.0, 1.0, 1.0),
    "red_phone": (0.05, 0.15, 1.0),     # red LED through a Bayer phone sensor (rough crosstalk)
    "red_only": (0.0, 0.0, 1.0),
    "mono": (1.0, 1.0, 1.0),            # mono sensor: same step in every (identical) channel
}


@dataclass
class LED:
    x: float
    y: float
    amp: float = 12.0
    sigma: float = 0.75
    freq: float = 1.0
    duty: float = 0.5
    phase: float = 0.0
    color: tuple = (1.0, 1.0, 1.0)
    code: tuple | None = None      # e.g. (1,0,1,1,0,0,1,0): repeated at chip_rate
    chip_rate: float = 0.0
    meta: dict = field(default_factory=dict)

    def waveform(self, tt):
        tt = np.asarray(tt, dtype=np.float64)
        if self.code is not None:
            c = np.asarray(self.code, dtype=np.float64)
            k = np.floor(tt * self.chip_rate - self.phase * len(c)).astype(np.int64) % len(c)
            return c[k]
        return core.square_wave(tt, self.freq, self.phase, self.duty)

    def to_dict(self):
        d = asdict(self)
        d["color"] = list(self.color)
        return d


# ----------------------------------------------------------------------------- PSF
def psf_patch(dx, dy, sigma, r=4):
    """Gaussian PSF on a (2r+1)^2 grid, centred at sub-pixel offset (dx, dy) from the
    middle pixel, scaled so the brightest *pixel* = 1 (amp is the core-pixel step)."""
    yy, xx = np.mgrid[-r:r + 1, -r:r + 1]
    g = np.exp(-((xx - dx) ** 2 + (yy - dy) ** 2) / (2 * sigma ** 2))
    return g / g.max()


# ----------------------------------------------------------------------------- raw path
def scene_to_raw(clip: core.Clip, i, x, y, shift=None):
    fx, fy = np.asarray(clip.flow[i, int(round(y)) // 2, int(round(x)) // 2], np.float32)
    if shift is not None:
        fx, fy = fx + shift[0], fy + shift[1]
    p = np.linalg.solve(clip.Hs[i], np.array([x + fx, y + fy, 1.0]))
    return p[0] / p[2], p[1] / p[2]


def raw_frames(clip: core.Clip, leds, shifts=None, base=None):
    """Callable i -> uint8 BGR raw frame with the LEDs drawn in. shifts: optional
    {led_index: (F,2) array} of residual misregistration (reference px) to apply."""
    tt = clip.tt
    waves = [led.waveform(tt) for led in leds]
    F, H, W = clip.shape
    R = 4

    def frame(i):
        fr = np.asarray(clip.bgr[i] if base is None else base(i)).astype(np.float32)
        for k, led in enumerate(leds):
            a = waves[k][i]
            if a == 0:
                continue
            sh = None if shifts is None or k not in shifts else shifts[k][i]
            x, y = scene_to_raw(clip, i, led.x, led.y, sh)
            ix, iy = int(round(x)), int(round(y))
            if ix < R or iy < R or ix >= W - R or iy >= H - R:
                continue
            g = a * led.amp * psf_patch(x - ix, y - iy, led.sigma, R)
            fr[iy - R:iy + R + 1, ix - R:ix + R + 1] += g[..., None] * np.asarray(led.color, np.float32)
        return np.clip(np.rint(fr), 0, 255).astype(np.uint8)

    return frame


ENCODERS = {
    # name: (codec, pix_fmt, bitrate, gop, options)
    "x264-base-8M-gop100": ("libx264", "yuv420p", 8e6, 100, {"profile": "baseline", "preset": "fast"}),
    "x264-base-20M-gop100": ("libx264", "yuv420p", 20e6, 100, {"profile": "baseline", "preset": "fast"}),
    "x264-base-50M-gop100": ("libx264", "yuv420p", 50e6, 100, {"profile": "baseline", "preset": "fast"}),
    "nvenc-h264-8M-gop100": ("h264_nvenc", "yuv420p", 8e6, 100, {"rc": "cbr", "preset": "p4", "profile": "baseline"}),
    # MJPEG (OV9281-like, intra only). qscale 2 = high quality, 8 = low.
    "mjpeg-q3": ("mjpeg", "yuvj420p", None, 1, {"q": 3}),
    "mjpeg-q8": ("mjpeg", "yuvj420p", None, 1, {"q": 8}),
}


def encode_decode(frame, F, W, H, name):
    """Encode frames (callable i -> BGR uint8) with ENCODERS[name] in memory, decode,
    return (list of BGR uint8 frames, Mbps)."""
    import av
    codec, pix_fmt, rate, gop, opts = ENCODERS[name]
    buf = io.BytesIO()
    out = av.open(buf, "w", format="mp4" if codec != "mjpeg" else "avi")
    vs = out.add_stream(codec, rate=100)
    vs.width, vs.height, vs.pix_fmt = W, H, pix_fmt
    o = {k: str(v) for k, v in opts.items() if k != "q"}
    if rate:
        vs.bit_rate = int(rate)
        o["g"] = str(gop)
        o["bf"] = "0"
    if codec == "libx264":
        kb = int(rate / 1000)
        o["x264-params"] = (f"keyint={gop}:min-keyint={gop}:scenecut=0:nal-hrd=cbr:"
                            f"vbv-maxrate={kb}:vbv-bufsize={kb}")
        o["threads"] = os.environ.get("BEACON_ENC_THREADS", "4")   # limit CPU load
    if codec == "mjpeg":   # fixed quantizer (like ffmpeg -q:v N)
        o["qmin"] = o["qmax"] = str(opts["q"])
        vs.bit_rate = 400_000_000
    vs.options = o
    for i in range(F):
        vf = av.VideoFrame.from_ndarray(frame(i), format="bgr24").reformat(format=pix_fmt)
        vf.pts = i
        for pkt in vs.encode(vf):
            out.mux(pkt)
    for pkt in vs.encode():
        out.mux(pkt)
    out.close()
    data = buf.getvalue()
    inp = av.open(io.BytesIO(data), "r")
    frames = [f.to_ndarray(format="bgr24") for f in inp.decode(video=0)]
    inp.close()
    return frames, len(data) * 8 / (F / 100) / 1e6


# ----------------------------------------------------------------------------- fast path
def hp_psf_patch(dx, dy, sigma, sigma_hp=4.0, r=13, extra_blur=0.35):
    """PSF after the pipeline's spatial high-pass (patch minus its Gaussian blur).
    extra_blur approximates the bilinear-warp smoothing of the raw path."""
    import cv2
    s = float(np.hypot(sigma, extra_blur))
    sharp = psf_patch(dx, dy, sigma, 4)
    soft = psf_patch(dx, dy, s, 4)
    q = np.zeros((2 * r + 1, 2 * r + 1))
    q[r - 4:r + 5, r - 4:r + 5] = soft * sharp.sum() / soft.sum()   # same flux as the sharp PSF
    return q - cv2.GaussianBlur(q, (0, 0), sigma_hp, borderType=cv2.BORDER_CONSTANT)


def inject_stack(stack, leds, tt, sigma_hp=4.0, r=13):
    """Add LEDs to a stabilized high-passed stack (F,3,H,W) fp16 in place (reference
    frame, no motion error, no codec)."""
    F, C, H, W = stack.shape
    for led in leds:
        ix, iy = int(round(led.x)), int(round(led.y))
        if ix < r or iy < r or ix >= W - r or iy >= H - r:
            continue
        p = hp_psf_patch(led.x - ix, led.y - iy, led.sigma, sigma_hp, r) * led.amp
        wv = torch.as_tensor(led.waveform(tt), dtype=torch.float32, device=stack.device)
        add = wv.view(F, 1, 1, 1) * torch.as_tensor(np.asarray(led.color), dtype=torch.float32,
                                                    device=stack.device).view(1, 3, 1, 1) \
            * torch.as_tensor(p, dtype=torch.float32, device=stack.device).view(1, 1, 2 * r + 1, 2 * r + 1)
        sl = stack[:, :, iy - r:iy + r + 1, ix - r:ix + r + 1]
        stack[:, :, iy - r:iy + r + 1, ix - r:ix + r + 1] = (sl.float() + add).half()
    return stack


# ----------------------------------------------------------------------------- sites
def random_sites(vfrac, n, rng, min_sep=40, margin=20, exclude=((562, 320, 60),), mask=None):
    """Random reference-frame sites that are in view >= 99% of the time, at least
    min_sep apart, and outside every (x, y, radius) exclusion disc (default: the real
    LED, which is held out)."""
    vf = vfrac.cpu().numpy() if torch.is_tensor(vfrac) else vfrac
    H, W = vf.shape
    ok = vf >= 0.99
    if mask is not None:
        ok &= mask
    ok[:margin] = ok[-margin:] = False
    ok[:, :margin] = ok[:, -margin:] = False
    yy, xx = np.mgrid[0:H, 0:W]
    for ex, ey, er in exclude:
        ok &= np.hypot(xx - ex, yy - ey) > er
    cand = np.argwhere(ok)
    rng.shuffle(cand)
    out = []
    for y, x in cand:
        if all((x - a) ** 2 + (y - b) ** 2 >= min_sep ** 2 for a, b in out):
            out.append((int(x), int(y)))
            if len(out) >= n:
                break
    return out
