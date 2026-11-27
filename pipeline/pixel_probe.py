"""Deep look at one location in the stabilized, high-passed stack.

- fine frequency scan of the square-wave matched filter (0.90-1.10 Hz)
- fold at best freq AND by frame index mod GOP (keyframe period)
- per-cycle ON/OFF means, cycle by cycle
- local maps (z at best template) around the point for each channel
usage: pixel_probe.py WORK x y [r] [gop]
"""
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

work = Path(sys.argv[1])
x0, y0 = int(sys.argv[2]), int(sys.argv[3])
R = int(sys.argv[4]) if len(sys.argv) > 4 else 1
GOP = int(sys.argv[5]) if len(sys.argv) > 5 else 100  # encoder keyframe interval (frames)
st = np.load(work / "gpu" / "stack_hp.npy", mmap_mode="r")
t = np.load(work / "t.npy")
tt = t - t[0]
F = len(t)
fidx = np.arange(F)
win = np.asarray(st[:, :, y0 - 12:y0 + 13, x0 - 12:x0 + 13], np.float32)  # (F,4,25,25)
c = 12
sig = win[:, :, c - R:c + R + 1, c - R:c + R + 1].mean((2, 3))  # (F,4)
CH = "BGRc"

# nuisance basis like gpu_detect
span = tt[-1]
nuis = [np.ones(F)] + [np.cos(np.pi * k * tt / span) for k in range(1, int(2 * span * 0.6) + 1)]
nuis += [((fidx % GOP) == j).astype(float) for j in range(3)] + [(fidx % GOP) / GOP - 0.5]
Q, _ = np.linalg.qr(np.stack(nuis, 1))
proj = lambda a: a - Q @ (Q.T @ a)
dof = F - Q.shape[1] - 1


def zscore(x, f, phi):
    s = proj(((tt * f - phi) % 1.0 < 0.5).astype(float))
    xo = proj(x)
    cc = s @ xo / np.linalg.norm(s)
    return cc / np.sqrt(max(xo @ xo - cc * cc, 1e-9) / dof), cc / np.linalg.norm(s)


freqs = np.arange(0.90, 1.1001, 0.002)
phis = np.arange(100) / 100
print(f"location ({x0},{y0}) r={R}")
best_all = {}
for ch in range(4):
    zmap = np.array([[zscore(sig[:, ch], f, p)[0] for p in phis] for f in freqs])
    i, j = np.unravel_index(np.argmax(zmap), zmap.shape)
    zf = zmap.max(1)
    k100 = np.argmin(abs(freqs - 1.0))
    best_all[ch] = (freqs[i], phis[j])
    _, amp = zscore(sig[:, ch], freqs[i], phis[j])
    print(f"  {CH[ch]}: best f={freqs[i]:.3f} Hz z={zmap[i,j]:.1f} on-off={amp:+.2f} DN first-ON={phis[j]/freqs[i]:.2f}s; "
          f"z@1.000={zf[k100]:.1f}; freq profile half-width ~{(zf > zf.max()*0.7).sum()*0.002:.3f} Hz")
    if ch == 2:
        zprof_R = zf
    if ch == 3:
        zprof_c = zf

fig, ax = plt.subplots(4, 1, figsize=(11, 12))
ax[0].plot(freqs, zprof_R, label="R")
ax[0].plot(freqs, zprof_c, label="R chroma")
ax[0].axvline(1.0, color="k", ls=":")
ax[0].set_title(f"({x0},{y0}) matched-filter z vs frequency (max over phase)")
ax[0].legend()
for ch, col in ((2, "r"), (1, "g"), (3, "m")):
    f, ph = best_all[2]
    x = proj(sig[:, ch])
    phase = (tt * f - ph) % 1.0
    b = np.floor(phase * 50).astype(int)
    ax[1].plot((np.arange(50) + 0.5) / 50, [x[b == k].mean() for k in range(50)], col, label=CH[ch])
ax[1].set_title(f"folded at best R freq {best_all[2][0]:.3f} Hz (0-0.5 = model ON)")
ax[1].legend()
for ch, col in ((2, "r"), (1, "g"), (3, "m")):
    x = sig[:, ch] - sig[:, ch].mean()
    b = (fidx % GOP) * 50 // GOP
    ax[2].plot(np.arange(50) * GOP / 50, [x[b == k].mean() for k in range(50)], col, label=CH[ch])
ax[2].set_title(f"folded by frame index mod {GOP} (keyframe at 0): artifact would jump at 0")
ax[2].legend()
x = sig[:, 2]
k = 9
ax[3].plot(tt, np.convolve(x, np.ones(k) / k, "same"), "r", lw=0.8)
f, ph = best_all[2]
m = (tt * f - ph) % 1.0 < 0.5
ax[3].fill_between(tt, x.min(), x.max(), where=m, color="orange", alpha=0.15, step="mid", label="model ON")
for kf in range(0, F, GOP):
    ax[3].axvline(tt[kf], color="k", ls=":", lw=0.8)
ax[3].set_title("R (90 ms smoothed); dotted = keyframes")
fig.tight_layout()
fig.savefig(work / f"probe_{x0}_{y0}.png", dpi=85)

# per-cycle on/off for R
f, ph = best_all[2]
cyc = np.floor(tt * f - ph).astype(int)
on = (tt * f - ph) % 1.0 < 0.5
x = proj(sig[:, 2])
print("  per-cycle R (on - off):", " ".join(f"{x[(cyc==q)&on].mean()-x[(cyc==q)&~on].mean():+.1f}"
                                            for q in range(cyc.min(), cyc.max() + 1)
                                            if ((cyc == q) & on).any() and ((cyc == q) & ~on).any()))
# local map of on-off amplitude for R and chroma at the R-best template
s = proj(((tt * f - ph) % 1.0 < 0.5).astype(float))
s = s / (s @ s)
for ch in (2, 3, 1):
    a = np.einsum("t,thw->hw", s, win[:, ch] - win[:, ch].mean(0))
    print(f"  local on-off map {CH[ch]} (25x25 around point, rows y{y0-12}..{y0+12}) peak at "
          f"dx={np.unravel_index(np.argmax(a), a.shape)[1]-12:+d} dy={np.unravel_index(np.argmax(a), a.shape)[0]-12:+d} "
          f"value {a.max():.1f}, map median |.| {np.median(abs(a)):.2f}")
    np.save(work / f"probe_map_{CH[ch]}_{x0}_{y0}.npy", a)
