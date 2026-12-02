"""Run detectors on the evaluation harness (injected LEDs with ground truth).

usage: run_harness.py WORK --det ols_z,ols_margin [--mode fast|raw|raw+ENCODER]
                       [--n 300] [--amps 2,3,4,6,8,12,16,24,32] [--color gray] [--seed 1]
                       [--hz 1.0] [--tag name]

Injection sites avoid a 60 px window around the real LED (held out). Writes
WORK/harness/<tag>_<det>.npz and prints Pd vs amplitude at fixed FA rates, the ROC
operating points and LED ranks.
"""
import argparse
import json
import sys
import time
from pathlib import Path

import numpy as np
import torch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pipeline"))
sys.path.insert(0, str(ROOT / "models"))
import core  # noqa: E402
import harness  # noqa: E402
import inject  # noqa: E402
import registry  # noqa: E402


def build_leds(vfrac, n, amps, color, hz, seed, mean_gray, sigma=(0.6, 1.2)):
    rng = np.random.default_rng(seed)
    sites = inject.random_sites(vfrac, n, rng, min_sep=40)
    leds = []
    for k, (x, y) in enumerate(sites):
        a = amps[k % len(amps)]
        led = inject.LED(x=x + rng.uniform(-0.5, 0.5), y=y + rng.uniform(-0.5, 0.5), amp=float(a),
                         sigma=float(rng.uniform(*sigma)), freq=float(hz * rng.uniform(0.985, 1.015)),
                         phase=float(rng.uniform(0, 1)), color=inject.COLORS[color])
        led.meta["contrast"] = float(a / max(mean_gray[y, x], 1.0))
        leds.append(led)
    return leds


def injected_stack(clip, leds, mode, work):
    if mode == "fast":
        st = torch.from_numpy(np.load(work / "core" / "stack3.npy")).to(core.DEV)
        return inject.inject_stack(st, leds, clip.tt)
    F, H, W = clip.shape
    fr = inject.raw_frames(clip, leds)
    if mode.startswith("raw+"):
        frames, mbps = inject.encode_decode(fr, F, W, H, mode[4:])
        print(f"  encoded {mode[4:]}: {mbps:.1f} Mbps")
        fr = frames
    st, _ = core.stabilize(clip, frames=fr)
    return st


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("work")
    ap.add_argument("--det", default="ols_z,ols_margin")
    ap.add_argument("--mode", default="fast")
    ap.add_argument("--n", type=int, default=300)
    ap.add_argument("--amps", default="2,3,4,6,8,12,16,24,32")
    ap.add_argument("--color", default="gray")
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--hz", type=float, default=1.0)
    ap.add_argument("--tag", default=None)
    args = ap.parse_args()
    work = Path(args.work)
    (work / "harness").mkdir(exist_ok=True)
    tag = args.tag or f"{args.mode}_s{args.seed}"
    t0 = time.time()
    clip = core.load_clip(work)
    vfrac = torch.from_numpy(np.load(work / "core" / "vfrac.npy")).to(core.DEV)
    mi = np.load(work / "core" / "mean_img.npy")
    mean_gray = 0.114 * mi[0] + 0.587 * mi[1] + 0.299 * mi[2]
    amps = [float(a) for a in args.amps.split(",")]
    leds = build_leds(vfrac, args.n, amps, args.color, args.hz, args.seed, mean_gray)
    print(f"{len(leds)} LEDs, mode {args.mode}")
    stack = injected_stack(clip, leds, args.mode, work)
    dur = float(clip.tt[-1])
    report = {}
    for dn in args.det.split(","):
        det = registry.get(dn, hz=args.hz, work=work)
        out = det(stack, vfrac, clip.tt)
        res = harness.evaluate(out, leds, vfrac, dur)
        rows = harness.pd_table(res, leds, "amp")
        print("\n" + harness.summary_line(res))
        print(f"  {'amp DN':>7s} {'n':>3s} " + " ".join(f"{'Pd@'+str(fa):>8s}" for fa in res["thr"]) +
              f" {'rank1':>6s} {'med.rank':>8s}")
        for r in rows:
            print(f"  {r['bin']:7.1f} {r['n']:3d} " + " ".join(f"{r['pd@'+str(fa)]:8.2f}" for fa in res["thr"]) +
                  f" {r['rank1']:6.2f} {r['median_rank']:8.1f}")
        cr = harness.pd_table(res, leds, "contrast", bins=[0, 0.02, 0.04, 0.08, 0.16, 0.32, 1.0])
        print("  by contrast C=amp/background: " + "; ".join(
            f"C {r['bin'][0]:.2f}-{r['bin'][1]:.2f}: Pd@0.5 {r['pd@0.5']:.2f} (n={r['n']})" for r in cr))
        catp = work / "diag" / "category.npy"
        if catp.exists():
            cat = np.load(catp)
            names = ["border", "sky-edge", "edge", "foliage", "grass", "other"]
            lc = np.array([cat[int(round(l.y)), int(round(l.x))] for l in leds])
            strong = np.array([l.amp >= 12 for l in leds])
            t = res["thr"][0.5]
            bycat = {names[c]: dict(n=int(((lc == c) & strong).sum()),
                                    pd=float((res["led_score"][(lc == c) & strong] >= t).mean()) if ((lc == c) & strong).any() else None)
                     for c in range(6)}
            print("  Pd@0.5 for amp>=12 DN by category: " + ", ".join(
                f"{k} {v['pd']:.2f} (n={v['n']})" for k, v in bycat.items() if v["n"]))
        else:
            bycat = None
        far, pd, ts = res["roc"]
        np.savez(work / "harness" / f"{tag}_{out['name']}.npz", led_score=res["led_score"], rank=res["rank"],
                 bg=res["bg"], decoy_bg=res["decoy_bg"] if res["decoy_bg"] is not None else np.array([]),
                 amps=np.array([l.amp for l in leds]), contrast=np.array([l.meta["contrast"] for l in leds]),
                 area_mpxs=res["area_mpxs"], far=far, pd=pd, ts=ts)
        report[out["name"]] = dict(thr=res["thr"], by_amp=rows, by_contrast=cr, by_category_amp_ge12=bycat,
                                   decoy_fa_at_thr={str(fa): float((res["decoy_bg"] >= t).sum() /
                                                                   (res["area_mpxs"] * res["n_decoy"]))
                                                    for fa, t in res["thr"].items()} if res["decoy_bg"] is not None else None)
        if "pfa" in out:
            report[out["name"]]["note"] = "detector also outputs calibrated pfa"
        del out
        torch.cuda.empty_cache()
    json.dump(report, open(work / "harness" / f"{tag}_report.json", "w"), indent=1, default=str)
    print(f"\ndone {time.time()-t0:.0f}s")


if __name__ == "__main__":
    main()
