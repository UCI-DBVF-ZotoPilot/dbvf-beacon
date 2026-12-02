"""Phase 1.3: which features separate a blinking LED from the top false hits?

Measured WITHOUT the real LED: positives are synthetic LEDs injected (fast path) into the
stabilized stack; negatives are the strongest local maxima of raw z in the original clip
at the decoy frequencies and at the target frequency, with a 60 px window around the
real LED (562, 320) excluded. Features are computed at each candidate's own best
(frequency, phase) from the search. Per-feature AUC (positives vs negatives) is
reported on raw-z-matched subsets.

usage: separating_features.py WORK [--channel luma|R] [--n 400]
"""
import argparse
import json
import sys
import time
from pathlib import Path

import numpy as np
import torch
from sklearn.metrics import roc_auc_score

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pipeline"))
import core  # noqa: E402
import features as feats  # noqa: E402
import inject  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("work")
ap.add_argument("--channel", default="luma", choices=["luma", "R"])
ap.add_argument("--n", type=int, default=400)
args = ap.parse_args()
work = Path(args.work)
out = work / "diag"
t0 = time.time()
clip = core.load_clip(work)
F, H, W = clip.shape
tt = clip.tt
stack = torch.from_numpy(np.load(work / "core" / "stack3.npy")).to(core.DEV)
vfrac = torch.from_numpy(np.load(work / "core" / "vfrac.npy")).to(core.DEV)
mean_img = np.load(work / "core" / "mean_img.npy")
mean_gray = 0.114 * mean_img[0] + 0.587 * mean_img[1] + 0.299 * mean_img[2]
valid = vfrac >= 0.9
wch = core.W_LUMA if args.channel == "luma" else core.W_R
Q = core.nuisance_basis(tt)
groups = [1.0, *core.DECOYS]
S, Sn, meta = core.template_bank(tt, groups, Q)
NT = Sn.shape[1] // len(groups)
motion = np.load(work / "motion.npy")
yy, xx = torch.meshgrid(torch.arange(H, device=core.DEV), torch.arange(W, device=core.DEV), indexing="ij")
far_led = ((xx - 562) ** 2 + (yy - 320) ** 2) > 60 ** 2


def search(stk):
    X = core.channel_mix(stk, wch)
    zmax, zarg = core.matched_filter(X, Q, Sn, len(groups))
    return X.view(F, H, W), zmax.view(len(groups), H, W), zarg.view(len(groups), H, W)


def hyp(zarg, g, x, y):
    ti = g * NT + int(zarg[g, y, x])
    return float(meta[ti][1]), float(meta[ti][2])


# ---------------- negatives from the clean clip
X, zmax, zarg = search(stack)
fx = feats.FeatureExtractor(X, Q, tt, mean_gray, motion)
neg = []
zdec, gdec = zmax[1:].max(0)
for kind, score, gsel in (("decoy", zdec, None), ("target", zmax[0], 0)):
    for x, y, z in core.nms_peaks(score, args.n, radius=10, valid=valid & far_led):
        g = (int(gdec[y, x]) + 1) if gsel is None else 0
        f, ph = hyp(zarg, g, x, y)
        neg.append(dict(kind=kind, x=x, y=y, f=f, **fx(x, y, f, ph)))
print(f"negatives: {len(neg)} in {time.time()-t0:.0f}s")

# ---------------- positives: inject, search, features at the found template
rng = np.random.default_rng(11)
sites = inject.random_sites(vfrac, args.n, rng, min_sep=40)
leds = [inject.LED(x=x + rng.uniform(-0.5, 0.5), y=y + rng.uniform(-0.5, 0.5),
                   amp=float(np.exp(rng.uniform(np.log(3), np.log(40)))), sigma=float(rng.uniform(0.6, 1.2)),
                   freq=float(rng.uniform(0.98, 1.02)), phase=float(rng.uniform(0, 1)), color=inject.COLORS["gray"])
        for x, y in sites]
inject.inject_stack(stack, leds, tt)
X, zmax, zarg = search(stack)
fx = feats.FeatureExtractor(X, Q, tt, mean_gray, motion)
pos = []
for led in leds:
    ix, iy = int(round(led.x)), int(round(led.y))
    win = zmax[0, iy - 2:iy + 3, ix - 2:ix + 3]
    k = int(torch.argmax(win))
    y, x = iy - 2 + k // 5, ix - 2 + k % 5
    f, ph = hyp(zarg, 0, x, y)
    pos.append(dict(kind="injected", x=x, y=y, f=f, amp=led.amp, **fx(x, y, f, ph)))
print(f"positives: {len(pos)} in {time.time()-t0:.0f}s")
json.dump(dict(pos=pos, neg=neg), open(out / f"sep_features_{args.channel}.json", "w"))

# ---------------- AUC per feature on raw-z-matched subsets
res = {}
for zlo, zhi in ((8, 20), (15, 40)):
    P = [p for p in pos if zlo <= p["z_ols"] <= zhi]
    for kind in ("decoy", "target"):
        N = [n for n in neg if n["kind"] == kind and zlo <= n["z_ols"] <= zhi]
        if len(P) < 15 or len(N) < 15:
            continue
        key = f"z{zlo}-{zhi}_vs_{kind}"
        row = {}
        for fn in feats.FEATURES:
            yv = np.r_[np.ones(len(P)), np.zeros(len(N))]
            sv = np.r_[[p[fn] for p in P], [n[fn] for n in N]]
            a = roc_auc_score(yv, sv)
            row[fn] = dict(auc=round(max(a, 1 - a), 3), led_higher=bool(a >= 0.5),
                           pos_median=round(float(np.median([p[fn] for p in P])), 3),
                           neg_median=round(float(np.median([n[fn] for n in N])), 3))
        res[key] = dict(n_pos=len(P), n_neg=len(N), features=dict(sorted(row.items(), key=lambda kv: -kv[1]["auc"])))
        print(f"\n{key}: {len(P)} injected vs {len(N)} {kind} hits")
        for fn, v in list(res[key]["features"].items())[:12]:
            print(f"  {fn:16s} AUC {v['auc']:.3f}  LED {'>' if v['led_higher'] else '<'}  "
                  f"median LED {v['pos_median']:8.3f}  hits {v['neg_median']:8.3f}")
json.dump(res, open(out / f"sep_auc_{args.channel}.json", "w"), indent=1)
print(f"done {time.time()-t0:.0f}s")
