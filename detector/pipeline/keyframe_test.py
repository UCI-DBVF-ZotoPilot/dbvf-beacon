"""Keyframe-confound check for a candidate point.

ProtoCam encodes with KEY_I_FRAME_INTERVAL = 1 s, i.e. a keyframe every 100
frames at 100 fps -- the same rate as a 1 Hz LED. Keyframes change image
sharpness for the whole picture. This folds the global sharpness (mean |high-pass|)
and the candidate's signal by frame index mod GOP and correlates them: a
keyframe artifact would track the global sharpness pulse; an LED would not.

usage: keyframe_test.py WORK x y [--gop 100]
"""
import argparse
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import torch

ap = argparse.ArgumentParser()
ap.add_argument("work")
ap.add_argument("x", type=int)
ap.add_argument("y", type=int)
ap.add_argument("--gop", type=int, default=100)
args = ap.parse_args()
w = Path(args.work)
st = np.load(w / "gpu" / "stack_hp.npy", mmap_mode="r")
vf = np.load(w / "gpu" / "valid_frac.npy")
F = st.shape[0]
dev = "cuda" if torch.cuda.is_available() else "cpu"
g = torch.from_numpy(vf >= 0.99).to(dev)
g[max(0, args.y - 30):args.y + 30, max(0, args.x - 30):args.x + 30] = False  # exclude the candidate
sharp = np.zeros(F)
for i in range(F):
    fr = torch.from_numpy(np.array(st[i, 1])).to(dev).float()
    sharp[i] = fr.abs()[g].mean().item()
pt = np.asarray(st[:, 1, args.y - 1:args.y + 2, args.x - 1:args.x + 2], np.float32).mean((1, 2))
fidx = np.arange(F)
nb = args.gop // 2


def fold(x):
    x = x - x.mean()
    b = (fidx % args.gop) * nb // args.gop
    return np.array([x[b == k].mean() for k in range(nb)])


fs, fp = fold(sharp), fold(pt)
r = np.corrcoef(fp, fs)[0, 1]
print(f"global sharpness pulse: {np.ptp(fs):.3f} DN p-p on a mean of {sharp.mean():.2f} "
      f"({100*np.ptp(fs)/sharp.mean():.1f}%)")
print(f"corr(candidate fold, global sharpness fold) = {r:+.2f}  "
      f"(near +/-1 -> keyframe artifact; near 0 -> independent of keyframes)")
xb = np.arange(nb) * args.gop / nb
plt.figure(figsize=(9, 3.5))
plt.plot(xb, fs / np.abs(fs).max(), label="global sharpness (norm)")
plt.plot(xb, fp / np.abs(fp).max(), label=f"candidate ({args.x},{args.y}) (norm)")
plt.xlabel(f"frame index mod {args.gop} (keyframe at 0)")
plt.legend()
plt.tight_layout()
plt.savefig(w / f"keyframe_test_{args.x}_{args.y}.png", dpi=85)
