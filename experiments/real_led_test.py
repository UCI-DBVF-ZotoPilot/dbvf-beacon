"""Phase 4: test detectors on the REAL LED (held out; never used for training or thresholds).

For each detector, on the clean clip (no injections):
  - whole-frame rank of the real LED at (562, 320): 1 + number of background local
    maxima (NMS 10 px, everything except a 12 px disc around the LED) scoring higher
  - margin: LED score minus the best background maximum
  - threshold needed (= the LED's score) and the calibrated false-alarm rate there
    (decoy-based fa_rate, where the detector provides it; the decoy calibration itself
    excludes a 60 px window around the LED)
  - the top background competitors (location, category)
Then the same for the first N seconds of the clip (how much video is needed).

usage: real_led_test.py WORK [--det ols_z,ols_margin,gls,gls-shape,learned-base]
                        [--durations 2,3,4,5,6,7.46] [--duration-det gls-shape,learned-base]
                        [--cooldown 20]
"""
import argparse
import json
import sys
import time
from pathlib import Path

import numpy as np
import torch
import torch.nn.functional as Fn

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "pipeline"), str(ROOT / "models")]
import core  # noqa: E402
import registry  # noqa: E402

LED = (562, 320)
CATS = ["border", "sky-edge", "edge", "foliage", "grass", "other"]


def score_led(out, vfrac, cat, led_r=3, own_r=12, nms_r=10, top=5):
    s = out["score"][0]
    H, W = s.shape
    x, y = LED
    led = float(s[y - led_r:y + led_r + 1, x - led_r:x + led_r + 1].max())
    yy, xx = torch.meshgrid(torch.arange(H, device=s.device), torch.arange(W, device=s.device), indexing="ij")
    m = (vfrac >= 0.9) & (((xx - x) ** 2 + (yy - y) ** 2) > own_r ** 2)
    sm = torch.where(m, s, torch.full_like(s, -1e9))
    pk = (sm == Fn.max_pool2d(sm[None, None], 2 * nms_r + 1, 1, nms_r)[0, 0]) & m
    bg = sm[pk]
    rank = 1 + int((bg >= led).sum())
    best = core.nms_peaks(s, top, nms_r, m)
    r = dict(led_score=round(led, 3), rank=rank, n_bg_maxima=int(pk.sum()),
             best_bg=round(float(bg.max()), 3), margin=round(led - float(bg.max()), 3),
             competitors=[dict(x=a, y=b, score=round(v, 2), cat=CATS[cat[b, a]]) for a, b, v in best])
    if "fa_rate" in out:
        r["fa_rate_at_led_per_mpxs"] = float(out["fa_rate"][y - led_r:y + led_r + 1, x - led_r:x + led_r + 1].min())
        r["pfa_frame_at_led"] = float(out["pfa_frame"][y - led_r:y + led_r + 1, x - led_r:x + led_r + 1].min())
        r["decoy_max"] = out.get("decoy_max")
    return r


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("work")
    ap.add_argument("--det", default="ols_z,ols_margin,gls,gls-shape,learned-base")
    ap.add_argument("--channels", default="luma,R")
    ap.add_argument("--durations", default="2,3,4,5,6")
    ap.add_argument("--duration-det", default="gls-shape,learned-base")
    ap.add_argument("--cooldown", type=float, default=20.0)
    ap.add_argument("--tag", default="")
    args = ap.parse_args()
    torch.set_num_threads(4)
    work = Path(args.work)
    clip = core.load_clip(work)
    stack = torch.from_numpy(np.load(work / "core" / "stack3.npy")).to(core.DEV)
    vfrac = torch.from_numpy(np.load(work / "core" / "vfrac.npy")).to(core.DEV)
    cat = np.load(work / "diag" / "category.npy")
    res = {"full": {}, "durations": {}}
    wmap = {"luma": core.W_LUMA, "R": core.W_R}
    for ch in args.channels.split(","):
        for dn in args.det.split(","):
            if ch != "luma" and dn.startswith("learned"):
                continue
            t0 = time.time()
            out = registry.get(dn, work=work, w=wmap[ch])(stack, vfrac, clip.tt)
            r = score_led(out, vfrac, cat)
            res["full"][f"{dn}/{ch}"] = r
            print(f"{dn:14s} {ch:4s} LED {r['led_score']:7.2f}  rank {r['rank']:4d}/{r['n_bg_maxima']}  "
                  f"best bg {r['best_bg']:7.2f}  margin {r['margin']:+6.2f}"
                  + (f"  FA@LED {r['fa_rate_at_led_per_mpxs']:.3f}/Mpx.s  Pfa(frame) {r['pfa_frame_at_led']:.3f}"
                     if "fa_rate_at_led_per_mpxs" in r else "") + f"  ({time.time()-t0:.0f}s)")
            print("      competitors: " + "; ".join(f"({c['x']},{c['y']}) {c['score']} {c['cat']}"
                                                   for c in r["competitors"]))
            del out
            torch.cuda.empty_cache()
            time.sleep(args.cooldown if dn.startswith("learned") else 2)
    if args.durations:
        fps = clip.fps
        for dsec in [float(v) for v in args.durations.split(",")]:
            for start in (0.0, clip.tt[-1] - dsec):          # first and last N seconds
                i0, i1 = int(round(start * fps)), int(round((start + dsec) * fps)) + 1
                sub = stack[i0:i1]
                tsub = clip.tt[i0:i1] - clip.tt[i0]
                for dn in args.duration_det.split(","):
                    det = registry.get(dn, work=work)
                    if hasattr(det, "Hs"):                 # learned
                        det.Hs = clip.Hs[i0:i1]
                        out = det(sub, vfrac, tsub)
                    elif hasattr(det, "gls"):              # statistical (a)
                        out = det(sub, vfrac, tsub, Hs=clip.Hs[i0:i1])
                    else:                                  # baseline OLS
                        out = det(sub, vfrac, tsub)
                    r = score_led(out, vfrac, cat)
                    key = f"{dn}/{dsec:.1f}s@{start:.1f}"
                    res["durations"][key] = r
                    print(f"  {key:28s} rank {r['rank']:4d}  margin {r['margin']:+6.2f}"
                          + (f"  FA@LED {r['fa_rate_at_led_per_mpxs']:.3f}/Mpx.s" if "fa_rate_at_led_per_mpxs" in r else ""))
                    del out
                    torch.cuda.empty_cache()
                    time.sleep(args.cooldown if dn.startswith("learned") else 3)
    json.dump(res, open(work / "diag" / f"real_led_test{args.tag}.json", "w"), indent=1)


if __name__ == "__main__":
    main()
