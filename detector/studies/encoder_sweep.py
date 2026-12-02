"""Encoder sweep: how much of a faint blinking LED survives each video encoder setting?

For each setting and LED brightness, a synthetic swaying clip with one 1 Hz LED is encoded
(beacon/synth.py) and run through the detector (beacon/detect.py). Reported: the LED's score,
its margin over the best decoy (> 0 = detected), and the bitrate actually produced.
PC encoders stand in for the phone's (use the trends, then confirm on the phone with ProtoCam's
encoder_* launch extras); MJPEG is what the OV9281 sends. MODELLED: synthetic ground and noise.
Finding behind "bitrate matters, and colour is lost" (docs/findings/FINDINGS.md, 2026-11-18).

    python studies/encoder_sweep.py [--amps 3,6,12] [--only name,name] [--seconds 6]
"""
import argparse
import os
import tempfile

import numpy as np

from beacon import codes, synth
from beacon.detect import detect


def x264(mbps, gop):
    """Constant-bitrate H.264 baseline with a keyframe every `gop` frames (the phone's default
    was 8 Mbps with one keyframe per second, i.e. gop 100 at 100 fps)."""
    kb = int(mbps * 1000)
    return dict(codec="libx264", bit_rate=mbps * 1e6,
                options={"profile": "baseline", "preset": "fast", "g": str(gop), "bf": "0",
                         "x264-params": f"keyint={gop}:min-keyint={gop}:scenecut=0:nal-hrd=cbr:"
                                        f"vbv-maxrate={kb}:vbv-bufsize={kb}"})


SETTINGS = {                               # name -> synth.make_clip encoder arguments
    "lossless": dict(codec="ffv1"),
    "x264-8M-gop100": x264(8, 100),
    "x264-20M-gop100": x264(20, 100),
    "x264-50M-gop100": x264(50, 100),
    "x264-8M-gop37": x264(8, 37),
    "x264-50M-allintra": x264(50, 1),
    "mjpeg-30M": dict(codec="mjpeg", bit_rate=30e6),
    "mjpeg-80M": dict(codec="mjpeg", bit_rate=80e6),
}

ap = argparse.ArgumentParser()
ap.add_argument("--amps", default="3,6,12", help="LED on-off step at its core pixel (DN)")
ap.add_argument("--only", default=None, help="comma-separated setting names")
ap.add_argument("--seconds", type=float, default=6.0)
a = ap.parse_args()
names = a.only.split(",") if a.only else list(SETTINGS)
wave = codes.firmware("sq1")

print(f"1 Hz LED, synthetic 640x400 @ 100 fps, {a.seconds:g} s, sway 20 px, noise 2 DN")
print(f"{'setting':20s} {'Mbps':>6s}  " + "  ".join(f"{'amp ' + v + ' DN: score (margin)':>26s}" for v in a.amps.split(",")))
with tempfile.TemporaryDirectory() as tmp:
    for name in names:
        cells, mbps = [], float("nan")
        for amp in (float(v) for v in a.amps.split(",")):
            path = os.path.join(tmp, f"{name}_{amp:g}.{'mp4' if 'x264' in name else 'mkv'}")
            truth = synth.make_clip(path, wave, seconds=a.seconds, amp=amp, **SETTINGS[name])
            mbps = os.path.getsize(path) * 8 / a.seconds / 1e6
            r = detect(path, ["sq1"], top=50, log=lambda *_: None)["modes"]["sq1"]
            hit = next((c for c in r["candidates"] if np.hypot(c["x"] - truth[0], c["y"] - truth[1]) <= 2), None)
            cells.append(f"{hit['score']:8.1f} ({hit['margin']:+6.1f})" if hit else f"{'not in top 50':>17s}")
        print(f"{name:20s} {mbps:6.1f}  " + "  ".join(f"{c:>26s}" for c in cells))
