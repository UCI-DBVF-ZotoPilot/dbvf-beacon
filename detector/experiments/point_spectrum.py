"""Open frequency scan at one reference-frame point of a stream_detect.py output.

Re-decodes the clip, follows the point with the saved homographies + residual flow,
high-passes a local patch, and reports the periodogram peaks (0.3-49 Hz), the fold at
the best frequency and per-cycle ON-OFF steps. Used to check labels: "which rate is this
LED really blinking at?" without assuming the two expected rates.

usage: point_spectrum.py CLIP OUTDIR x y [--start S]
"""
import argparse
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pipeline"))
import stream_detect as sd  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("clip")
ap.add_argument("out")
ap.add_argument("x", type=int)
ap.add_argument("y", type=int)
ap.add_argument("--start", type=float, default=0.0)
a = ap.parse_args()
out = Path(a.out)
Hs = np.load(out / "homographies.npy")
flows = np.load(out / "tile_flow_halfres.npy")
tt = np.load(out / "t.npy")
summ = json.load(open(out / "summary.json"))
t_all, W, H = sd.probe(a.clip)
i0 = int(np.searchsorted(t_all, a.start))
i1 = i0 + len(tt)
c = dict(x=a.x, y=a.y, freq=1.0, first_on_s=0.0)
# reuse probe_points' sampling, but keep the raw series
import cv2  # noqa: E402
F = len(tt)
ser = np.zeros(F, np.float32)
Hinv = np.linalg.inv(Hs)
Ht_, Wt_ = flows.shape[-2:]
r = 16
yy, xx = np.mgrid[-r:r + 1, -r:r + 1].astype(np.float32)
tx = min(max((a.x - 3.5) / 8, 0), Wt_ - 1)
ty = min(max((a.y - 3.5) / 8, 0), Ht_ - 1)
for k, g in sd.prefetch(sd.frames(a.clip, i0, i1)):
    fi = k - i0
    fx, fy = flows[fi, :, int(round(ty)), int(round(tx))].astype(np.float32)
    px, py = a.x + xx + fx, a.y + yy + fy
    h = Hinv[fi]
    den = h[2, 0] * px + h[2, 1] * py + h[2, 2]
    sx = ((h[0, 0] * px + h[0, 1] * py + h[0, 2]) / den).astype(np.float32)
    sy = ((h[1, 0] * px + h[1, 1] * py + h[1, 2]) / den).astype(np.float32)
    p = cv2.remap(g.astype(np.float32), sx, sy, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)
    ser[fi] = (p - cv2.GaussianBlur(p, (0, 0), 4))[r - 1:r + 2, r - 1:r + 2].mean()
x = ser - ser.mean()
# detrend slow drift (< 0.3 Hz) with a running mean
k = int(round(3.0 / np.median(np.diff(tt))))
x = x - np.convolve(x, np.ones(k) / k, "same")
# Lomb-style periodogram on a fine grid using actual timestamps
fgrid = np.arange(0.3, 49.0, 0.002)
P = np.zeros_like(fgrid)
for j in range(0, len(fgrid), 500):
    f = fgrid[j:j + 500, None]
    e = np.exp(-2j * np.pi * f * tt[None])
    P[j:j + 500] = np.abs(e @ x) ** 2 / len(x)
noise = np.median(P)
order = np.argsort(P)[::-1]
peaks = []
for i in order:
    if all(abs(fgrid[i] - q) > 0.05 for q, _ in peaks):
        peaks.append((float(fgrid[i]), float(P[i] / noise)))
    if len(peaks) == 8:
        break
print(f"point ({a.x},{a.y}): ser std {x.std():.2f} DN; periodogram peaks (Hz : power/median):")
print("  " + ", ".join(f"{f:.3f}:{p:.0f}" for f, p in peaks))
f0 = peaks[0][0]
best = max(((abs(np.sum(x * (((tt * f0 - ph) % 1) < 0.5)) - x.sum() / 2), ph) for ph in np.arange(100) / 100))
ph = best[1]
on = ((tt * f0 - ph) % 1) < 0.5
cyc = np.floor(tt * f0 - ph).astype(int)
steps = np.array([x[(cyc == q) & on].mean() - x[(cyc == q) & ~on].mean() for q in np.unique(cyc)
                  if ((cyc == q) & on).sum() > 1 and ((cyc == q) & ~on).sum() > 1])
sgn = np.sign(steps.mean())
print(f"  at {f0:.4f} Hz: ON-OFF {abs(steps.mean()):.2f} DN over {len(steps)} cycles, "
      f"{100*(sgn*steps > 0).mean():.0f}% of cycles same sign; harmonics: " +
      ", ".join(f"{n}f {np.interp(n*f0, fgrid, P)/noise:.0f}" for n in (2, 3, 5) if n * f0 < 49))
# which part of the clip carries the signal (5 s blocks)
blk = []
for b0 in np.arange(0, tt[-1], 5.0):
    m = (tt >= b0) & (tt < b0 + 5)
    if (m & on).sum() > 5 and (m & ~on).sum() > 5:
        blk.append(round(float(sgn * (x[m & on].mean() - x[m & ~on].mean())), 1))
print("  ON-OFF per 5 s block:", blk)
