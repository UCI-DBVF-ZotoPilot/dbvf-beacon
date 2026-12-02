"""Phase 4 diagnosis: where does the real LED sit in the feature distributions of the
training data (injected positives vs background negatives)? Diagnostic only: nothing
here feeds back into training or thresholds.

usage: real_led_diagnose.py WORK
"""
import sys
from pathlib import Path

import numpy as np
import torch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "pipeline"), str(ROOT / "models")]
import core  # noqa: E402
import learned  # noqa: E402
import stat_detector  # noqa: E402

work = Path(sys.argv[1])
clip = core.load_clip(work)
stack = torch.from_numpy(np.load(work / "core" / "stack3.npy")).to(core.DEV)
vfrac = torch.from_numpy(np.load(work / "core" / "vfrac.npy")).to(core.DEV)
mi = np.load(work / "core" / "mean_img.npy")
mg = 0.114 * mi[0] + 0.587 * mi[1] + 0.299 * mi[2]
go = stat_detector.GLS(shape=True, name="gls-shape")(stack, vfrac, clip.tt, Hs=clip.Hs)
go_plain = stat_detector.GLS(shape=False)(stack, vfrac, clip.tt, Hs=clip.Hs)
x0, y0 = 562, 320
win = go["score"][0, y0 - 3:y0 + 4, x0 - 3:x0 + 4]
k = int(torch.argmax(win))
y, x = y0 - 3 + k // 7, x0 - 3 + k % 7
ti = int(go["zarg"][0, y, x])
_, f, ph = go["meta"][ti]
print(f"real LED best pixel ({x},{y}) f={f:.3f} first-ON={ph/f:.2f}s gls={float(go_plain['score'][0,y,x]):.2f} "
      f"gls-shape={float(go['score'][0,y,x]):.2f} (shape penalty {float(go_plain['score'][0,y,x]-go['score'][0,y,x]):.2f})")
fx = learned.make_fx(stack, core.W_LUMA, clip.tt, mg, clip.Hs)
other = float(go["score"][1:, y, x].max())
row = learned.featurize(fx, [(x, y, 0, float(f), float(ph), float(go["score"][0, y, x]), other)])[0]
dss = [np.load(p) for p in sorted((work / "learned").glob("ds_fast_*_luma.npz"))]
X = np.concatenate([d["X"] for d in dss])
yv = np.concatenate([d["y"] for d in dss])
z = X[:, learned.ALL_FEATURES.index("z_ols")]
pos = X[(yv == 1) & (z > 15) & (z < 40)]
neg = X[(yv == 0) & (z > 15)]
print(f"\n{'feature':16s} {'real LED':>9s}  {'pct in injected (z15-40)':>24s}  {'pct in negatives (z>15)':>24s}")
for i, fn in enumerate(learned.ALL_FEATURES):
    pp = 100 * (pos[:, i] < row[i]).mean()
    pn = 100 * (neg[:, i] < row[i]).mean()
    flag = "  <-- outside injected range" if pp < 3 or pp > 97 else ""
    print(f"{fn:16s} {row[i]:9.3f}  {pp:23.0f}%  {pn:23.0f}%{flag}")
