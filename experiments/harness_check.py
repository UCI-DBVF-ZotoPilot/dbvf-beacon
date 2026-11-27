"""Phase 2: check the injector. Same LED sites through each injection path:

  fast        added to the stabilized high-passed stack (no warp, no rounding, no codec)
  raw         drawn into raw frames through homography + flow, 8-bit, re-stabilized
  raw+jitter  as raw, plus the measured local residual misregistration at the site
  raw+<enc>   raw, then re-encoded with a PC encoder (phone proxy / MJPEG), decoded

Reports, per path and amplitude, the fraction of the injected ON-OFF step recovered at
the LED (true-phase regression, luma, best of the 3x3 core) and the OLS z.

usage: harness_check.py WORK [--enc x264-base-8M-gop100,mjpeg-q3] [--n 120]
"""
import argparse
import json
import sys
import time
from pathlib import Path

import numpy as np
import torch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pipeline"))
import core  # noqa: E402
import inject  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("work")
ap.add_argument("--enc", default="x264-base-8M-gop100,x264-base-50M-gop100,mjpeg-q3")
ap.add_argument("--n", type=int, default=120)
args = ap.parse_args()
work = Path(args.work)
t0 = time.time()
clip = core.load_clip(work)
F, H, W = clip.shape
tt = clip.tt
vfrac = torch.from_numpy(np.load(work / "core" / "vfrac.npy")).to(core.DEV)
rng = np.random.default_rng(5)
AMPS = [6.0, 12.0, 24.0]
sites = inject.random_sites(vfrac, args.n, rng, min_sep=60)
leds = [inject.LED(x=x + rng.uniform(-0.5, 0.5), y=y + rng.uniform(-0.5, 0.5), amp=AMPS[k % 3], sigma=0.75,
                   freq=1.0, phase=float(rng.uniform(0, 1)), color=inject.COLORS["gray"])
        for k, (x, y) in enumerate(sites)]
Q = core.nuisance_basis(tt)
Qf = Q.float()


def measure(stack):
    X = core.channel_mix(stack, core.W_LUMA).view(F, H, W)
    rows = []
    for led in leds:
        s = torch.as_tensor(led.waveform(tt), device=core.DEV)
        s = (s - Q @ (Q.T @ s)).float()
        ix, iy = int(round(led.x)), int(round(led.y))
        x = X[:, iy - 1:iy + 2, ix - 1:ix + 2].reshape(F, 9)
        x = x - Qf @ (Qf.T @ x)
        a = (s @ x) / (s @ s)
        c = (s @ x) / s.norm()
        z = c / (((x * x).sum(0) - c * c).clamp_min(1e-9) / (F - Q.shape[1] - 1)).sqrt()
        k = int(torch.argmax(a))
        rows.append((float(a[k]), float(z[k])))
    return np.array(rows)


def local_shift_series(stack, x, y, r=20, core_r=3):
    pt = core.channel_mix(stack, core.W_LUMA, y - r, y + r + 1).view(F, 2 * r + 1, W)[:, :, x - r:x + r + 1]
    pt = pt.cpu().numpy().astype(np.float64)
    g = pt.mean(0)
    gy, gx = np.gradient(g)
    m = np.ones_like(g, bool)
    m[r - core_r:r + core_r + 1, r - core_r:r + core_r + 1] = False
    return -np.linalg.lstsq(np.column_stack([gx[m], gy[m]]), (pt - g)[:, m].T, rcond=None)[0].T


results = {}
base = torch.from_numpy(np.load(work / "core" / "stack3.npy")).to(core.DEV)
base_m = measure(base)          # what is already there (should be ~0)
st = base.clone()
inject.inject_stack(st, leds, tt)
results["fast"] = measure(st) - base_m * 0
shifts = {k: local_shift_series(base, int(round(l.x)), int(round(l.y))) for k, l in enumerate(leds)}
print(f"fast done {time.time()-t0:.0f}s; local shift rms median "
      f"{np.median([np.sqrt((s ** 2).sum(1).mean()) for s in shifts.values()]):.3f} px")
del st, base
torch.cuda.empty_cache()

paths = [("raw", None, None), ("raw+jitter", None, shifts)] + [(f"raw+{e}", e, None) for e in args.enc.split(",") if e]
for name, enc, sh in paths:
    fr = inject.raw_frames(clip, leds, shifts=sh)
    mbps = float("nan")
    if enc:
        frames, mbps = inject.encode_decode(fr, F, W, H, enc)
        src = frames
    else:
        src = fr
    stk, _ = core.stabilize(clip, frames=src)
    results[name] = measure(stk)
    del stk
    torch.cuda.empty_cache()
    print(f"{name} done ({mbps:.1f} Mbps) {time.time()-t0:.0f}s")

amps = np.array([l.amp for l in leds])
summary = {}
print("\nkept fraction of the injected step (median [IQR]) and OLS z (median), gray LED, luma:")
for name, r in results.items():
    row = {}
    line = f"  {name:26s}"
    for a in AMPS:
        m = amps == a
        kept = r[m, 0] / a
        row[str(a)] = dict(kept_median=float(np.median(kept)), kept_iqr=[float(x) for x in np.percentile(kept, [25, 75])],
                           z_median=float(np.median(r[m, 1])))
        line += f"  {a:4.0f} DN: {np.median(kept):5.2f} [{np.percentile(kept,25):.2f},{np.percentile(kept,75):.2f}] z {np.median(r[m,1]):5.1f}"
    summary[name] = row
    print(line)
json.dump(summary, open(work / "diag" / "harness_check.json", "w"), indent=1)
print(f"done {time.time()-t0:.0f}s")
