"""Build injection datasets and train the learned detector (b).

Every dataset config injects ~300 LEDs into the clip (fast path, or raw path with an
optional re-encode), runs the GLS candidate stage, extracts features and labels:
  positive  = the best target-group candidate within 3 px of an injected LED
  discarded = any other candidate within 15 px of an injected LED
  negative  = every other candidate (target AND decoy groups)
A 60 px window around the real LED (562, 320) is excluded everywhere (held out).

Validation: 2-fold spatial cross-validation on a 128 px checkerboard (training and test
candidates never share a block), harness-style metrics per fold.

usage: train_learned.py WORK [--name learned-base] [--configs all|quick] [--w luma]
"""
import argparse
import json
import sys
import time
from pathlib import Path

import numpy as np
import torch
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.metrics import roc_auc_score

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "pipeline"), str(ROOT / "models"), str(ROOT / "experiments")]
import core  # noqa: E402
import inject  # noqa: E402
import learned  # noqa: E402
import stat_detector  # noqa: E402
from run_harness import build_leds, injected_stack  # noqa: E402

CONFIGS = {
    "fast_a": dict(mode="fast", amps=[3, 4, 6, 8, 12, 16, 24, 32, 48], seed=101, color="gray"),
    "fast_b": dict(mode="fast", amps=[3, 4, 6, 8, 12, 16, 24, 32, 48], seed=102, color="gray"),
    "raw": dict(mode="raw", amps=[4, 6, 8, 12, 16, 24, 32, 48, 64], seed=201, color="gray"),
    "x264_8M_a": dict(mode="raw+x264-base-8M-gop100", amps=[8, 12, 16, 24, 32, 48, 64, 96, 128], seed=301, color="gray"),
    "x264_8M_b": dict(mode="raw+x264-base-8M-gop100", amps=[8, 12, 16, 24, 32, 48, 64, 96, 128], seed=302, color="gray"),
    "x264_8M_red": dict(mode="raw+x264-base-8M-gop100", amps=[24, 32, 48, 64, 96, 128, 192, 256, 320], seed=303,
                        color="red_phone"),
    "nvenc_8M": dict(mode="raw+nvenc-h264-8M-gop100", amps=[8, 12, 16, 24, 32, 48, 64, 96, 128], seed=311, color="gray"),
    "x264_50M": dict(mode="raw+x264-base-50M-gop100", amps=[4, 6, 8, 12, 16, 24, 32, 48, 64], seed=401, color="gray"),
    "mjpeg_q3": dict(mode="raw+mjpeg-q3", amps=[4, 6, 8, 12, 16, 24, 32, 48, 64], seed=601, color="gray"),
    "fast_c": dict(mode="fast", amps=[2, 3, 4, 6, 8, 10, 12, 16, 24], seed=103, color="gray"),
    "fast_d": dict(mode="fast", amps=[3, 4, 6, 8, 12, 16, 24, 32, 48], seed=104, color="gray"),
}
QUICK = ["fast_a", "x264_8M_a"]
# Fast path only (no re-encoding: CPU+GPU load from x264 coincided with two system
# crashes on the dev laptop, 2026-11-18). Fast-path amplitude = post-codec amplitude.
FASTONLY = ["fast_a", "fast_b", "fast_c", "fast_d"]
CODEC = FASTONLY + ["x264_8M_a", "x264_8M_b", "x264_8M_red"]


def build_dataset(work, clip, vfrac, mean_gray, tag, cfg, w, n=300, hz=1.0):
    path = work / "learned" / f"ds_{tag}.npz"
    if path.exists():
        return dict(np.load(path, allow_pickle=True))
    t0 = time.time()
    leds = build_leds(vfrac, n, cfg["amps"], cfg["color"], hz, cfg["seed"], mean_gray)
    stack = injected_stack(clip, leds, cfg["mode"], work)
    go = stat_detector.GLS(w=w, hz=hz, shape=True, name="gls-shape")(stack, vfrac, clip.tt, Hs=clip.Hs)
    cands = learned.candidates(go, vfrac)
    # make sure every LED has its own candidate (best target-group score within 3 px)
    z0 = go["score"][0]
    NT = go["meta"].shape[0] // len(go["groups"])
    have = {(c[0], c[1]) for c in cands if c[2] == 0}
    for led in leds:
        ix, iy = int(round(led.x)), int(round(led.y))
        win = z0[iy - 3:iy + 4, ix - 3:ix + 4]
        k = int(torch.argmax(win))
        y, x = iy - 3 + k // 7, ix - 3 + k % 7
        if (x, y) not in have:
            ti = int(go["zarg"][0, y, x])
            _, f, ph = go["meta"][ti]
            other = float(go["score"][1:, y, x].max())
            cands.append((x, y, 0, float(f), float(ph), float(z0[y, x]), other))
    lx = np.array([l.x for l in leds])
    ly = np.array([l.y for l in leds])
    lab, keep, led_idx = [], [], []
    for x, y, g, *_ in cands:
        d = np.hypot(lx - x, ly - y)
        j = int(np.argmin(d))
        if g == 0 and d[j] <= 3:
            lab.append(1); keep.append(True); led_idx.append(j)
        elif d[j] <= 15:
            lab.append(0); keep.append(False); led_idx.append(-1)
        else:
            lab.append(0); keep.append(True); led_idx.append(-1)
    lab, keep, led_idx = np.array(lab), np.array(keep), np.array(led_idx)
    # one positive per LED: the highest-GLS one
    gls_s = np.array([c[5] for c in cands])
    for j in np.unique(led_idx[led_idx >= 0]):
        ii = np.nonzero(led_idx == j)[0]
        best = ii[np.argmax(gls_s[ii])]
        keep[ii[ii != best]] = False
    sel = np.nonzero(keep)[0]
    cands = [cands[i] for i in sel]
    fx = learned.make_fx(stack, w, clip.tt, mean_gray, clip.Hs)
    X = learned.featurize(fx, cands)
    meta = np.array([(c[0], c[1], c[2]) for c in cands])
    amp = np.array([leds[j].amp if j >= 0 else 0 for j in led_idx[sel]])
    ds = dict(X=X, y=lab[sel], xyg=meta, amp=amp, led=led_idx[sel], cols=np.array(learned.ALL_FEATURES))
    path.parent.mkdir(exist_ok=True)
    np.savez(path, **ds)
    print(f"  dataset {tag}: {len(sel)} candidates, {int(lab[sel].sum())} positives, {time.time()-t0:.0f}s")
    del stack, fx, go
    import gc
    gc.collect()
    torch.cuda.empty_cache()
    return ds


def fold_of(xyg, block=128):
    return ((xyg[:, 0] // block) + (xyg[:, 1] // block)) % 2


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("work")
    ap.add_argument("--name", default="learned-base")
    ap.add_argument("--configs", default="all")
    ap.add_argument("--w", default="luma")
    ap.add_argument("--cooldown", type=float, default=45.0, help="seconds of idle between new datasets")
    args = ap.parse_args()
    work = Path(args.work)
    clip = core.load_clip(work)
    vfrac = torch.from_numpy(np.load(work / "core" / "vfrac.npy")).to(core.DEV)
    mi = np.load(work / "core" / "mean_img.npy")
    mean_gray = 0.114 * mi[0] + 0.587 * mi[1] + 0.299 * mi[2]
    w = {"luma": core.W_LUMA, "R": core.W_R}[args.w]
    names = {"all": list(CONFIGS), "quick": QUICK, "fastonly": FASTONLY, "codec": CODEC}.get(args.configs) or args.configs.split(",")
    torch.set_num_threads(4)
    dss = {}
    for nm in names:
        fresh = not (work / "learned" / f"ds_{nm}_{args.w}.npz").exists()
        dss[nm] = build_dataset(work, clip, vfrac, mean_gray, f"{nm}_{args.w}", CONFIGS[nm], w)
        if fresh and args.cooldown:
            time.sleep(args.cooldown)       # let the laptop cool between GPU bursts
    cols = [c for c in learned.ALL_FEATURES if c not in learned.DROP]
    idx = [learned.ALL_FEATURES.index(c) for c in cols]
    X = np.concatenate([d["X"][:, idx] for d in dss.values()])
    y = np.concatenate([d["y"] for d in dss.values()])
    xyg = np.concatenate([d["xyg"] for d in dss.values()])
    amp = np.concatenate([d["amp"] for d in dss.values()])
    src = np.concatenate([[k] * len(d["y"]) for k, d in dss.items()])
    fold = fold_of(xyg)
    print(f"total {len(y)} candidates, {int(y.sum())} positives, features {len(cols)}")

    def model():
        return HistGradientBoostingClassifier(max_iter=300, learning_rate=0.06, max_leaf_nodes=31,
                                              min_samples_leaf=40, l2_regularization=1.0,
                                              class_weight="balanced", random_state=0)
    cv = {}
    oof = np.zeros(len(y))
    for f in (0, 1):
        m = model().fit(X[fold != f], y[fold != f])
        oof[fold == f] = m.decision_function(X[fold == f])
    cv["auc_all"] = float(roc_auc_score(y, oof))
    # harness-style, per dataset: thresholds from target-group negatives, Pd per amplitude
    for nm in names:
        s = src == nm
        neg = oof[s & (y == 0) & (xyg[:, 2] == 0)]
        dec = oof[s & (y == 0) & (xyg[:, 2] > 0)]
        pos = oof[s & (y == 1)]
        a = amp[s & (y == 1)]
        thr0 = neg.max()
        row = {"thr_max_bg": float(thr0), "decoy_frac_above": float((dec > thr0).mean()),
               "pd_by_amp": {str(v): float((pos[a == v] > thr0).mean()) for v in np.unique(a)}}
        cv[nm] = row
        print(f"  CV {nm:12s} Pd (above every target-group background candidate in the same fold-set): " +
              " ".join(f"{k}:{v:.2f}" for k, v in row["pd_by_amp"].items()))
    print(f"  CV AUC all: {cv['auc_all']:.4f}")
    final = model().fit(X, y)
    # permutation-free importance proxy: drop in AUC when a feature is shuffled (on OOF model 0)
    det = learned.LearnedDetector(final, cols, w=w, name=args.name)
    det.save(ROOT / "models" / "trained" / args.name,
             dict(trained_on=names, n=len(y), n_pos=int(y.sum()), clip=str(clip.work), excluded="(562,320) r=60",
                  cv=cv, model="HistGradientBoostingClassifier(max_iter=300, lr=0.06, leaves=31, min_leaf=40, l2=1)",
                  date="2026-11-18"))
    json.dump(cv, open(work / "learned" / f"cv_{args.name}.json", "w"), indent=1)
    print("saved", args.name)


if __name__ == "__main__":
    main()
