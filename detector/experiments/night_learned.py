"""Run the learned detectors (and gls-shape / ols for reference) on 7.5 s windows of
long clips that were already processed by stream_detect.py.

For each clip: decode a window (Y plane), register it (stream_detect.register), compute
half-res DIS residual flow, stabilize into a single-channel luma stack (1.5 GB at
1280x800), then run the detectors at each blink rate. The beacon position known from
the full-clip run (cross_clip.json, full-clip reference coords) is mapped into the
window's reference frame through the full-clip homographies and the detector is scored
there: rank among the window's background maxima, margin, decoy-calibrated FA.

usage: night_learned.py ROOT [--models learned-codec,learned-base] [--start-frac 0.45]
                        [--dur 7.47] [--kt 1000 --kd 300]
"""
import argparse
import concurrent.futures as cf
import glob
import json
import sys
import threading
import time
from pathlib import Path

import cv2
import numpy as np
import torch
import torch.nn.functional as Fn

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "pipeline"), str(ROOT / "models")]
import core  # noqa: E402
import registry  # noqa: E402
import stream_detect as sd  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("root")
ap.add_argument("--models", default="learned-codec,learned-base")
ap.add_argument("--start-frac", type=float, default=0.45)
ap.add_argument("--dur", type=float, default=7.47)
ap.add_argument("--kt", type=int, default=1000)
ap.add_argument("--kd", type=int, default=300)
ap.add_argument("--only", default=None)
a = ap.parse_args()
root = Path(a.root)
cross = {r["clip"]: r for r in json.load(open(root / "cross_clip.json"))}
torch.set_num_threads(4)


def build_window(clip_path, sdir, wdir):
    wdir.mkdir(exist_ok=True)
    if (wdir / "gray.npy").exists():
        return
    t_all, W, H = sd.probe(clip_path)
    i0 = int(np.searchsorted(t_all, a.start_frac * t_all[-1]))
    i1 = int(np.searchsorted(t_all, t_all[i0] + a.dur)) + 1
    gray = np.stack([g for _, g in sd.frames(clip_path, i0, i1)])
    Hs, inl, bad, ref, refk, dark = sd.register(clip_path, i0, i1)
    S = np.diag([0.5, 0.5, 1.0])
    Si = np.linalg.inv(S)
    refh = cv2.resize(ref, None, fx=0.5, fy=0.5, interpolation=cv2.INTER_AREA)
    loc = threading.local()

    def dis(k):
        if not hasattr(loc, "d"):
            loc.d = cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_MEDIUM)
        gh = cv2.resize(gray[k], None, fx=0.5, fy=0.5, interpolation=cv2.INTER_AREA)
        wh = cv2.warpPerspective(gh, S @ Hs[k] @ Si, (W // 2, H // 2), flags=cv2.INTER_LINEAR)
        return (cv2.GaussianBlur(loc.d.calc(refh, wh, None), (0, 0), 2) * 2.0).astype(np.float16)
    with cf.ThreadPoolExecutor(6) as ex:
        flow = np.stack(list(ex.map(dis, range(len(gray)))))
    np.save(wdir / "gray.npy", gray)
    np.save(wdir / "homographies.npy", Hs)
    np.save(wdir / "flow_half.npy", flow)
    np.save(wdir / "t.npy", t_all[i0:i1] - t_all[i0])
    json.dump(dict(i0=i0, i1=i1, ref_abs=i0 + (i1 - i0) // 2, inliers_median=float(np.median(inl)),
                   fallback=int(bad.sum())), open(wdir / "window.json", "w"))


def led_in_window(sdir, wdir, clipname):
    r = cross.get(clipname)
    if not r or "led_in_clip" not in r:
        return None
    Hf = np.load(sdir / "homographies.npy")          # full clip: frame -> full ref
    k = json.load(open(wdir / "window.json"))["ref_abs"]
    x, y = r["led_in_clip"]
    p = np.linalg.solve(Hf[k], np.array([x, y, 1.0]))  # full ref -> window ref frame (= frame k)
    return p[0] / p[2], p[1] / p[2]


def score_at(out, vfrac, led, own_r=12, nms_r=10, r=4):
    s = out["score"][0]
    H, W = s.shape
    x, y = int(round(led[0])), int(round(led[1]))
    v = float(s[y - r:y + r + 1, x - r:x + r + 1].max())
    yy, xx = torch.meshgrid(torch.arange(H, device=s.device), torch.arange(W, device=s.device), indexing="ij")
    m = (vfrac >= 0.5) & (((xx - x) ** 2 + (yy - y) ** 2) > own_r ** 2)
    sm = torch.where(m, s, torch.full_like(s, -1e9))
    pk = (sm == Fn.max_pool2d(sm[None, None], 2 * nms_r + 1, 1, nms_r)[0, 0]) & m & (sm > -29)
    bg = sm[pk]
    top = core.nms_peaks(s, 1, nms_r, vfrac >= 0.5)[0]
    fa = float(out["fa_rate"][y - r:y + r + 1, x - r:x + r + 1].min()) if "fa_rate" in out else None
    return dict(score=round(v, 3), rank=1 + int((bg >= v).sum()), best_bg=round(float(bg.max()), 3),
                margin=round(v - float(bg.max()), 3), fa_per_mpxs=fa,
                top_hit=(top[0], top[1]), top_dist=round(float(np.hypot(top[0] - led[0], top[1] - led[1])), 1))


results = {}
for sdir in sorted(p for p in root.iterdir() if (p / "summary.json").exists()):
    if a.only and a.only not in sdir.name:
        continue
    clip_path = json.load(open(sdir / "summary.json"))["clip"]
    if sdir.name.startswith("HIGH_SLOW_BLINK_CALM_214514"):
        continue                                     # 7.6 s clip: already a single window
    wdir = root / "windows" / sdir.name
    (root / "windows").mkdir(exist_ok=True)
    t0 = time.time()
    build_window(clip_path, sdir, wdir)
    gray = np.load(wdir / "gray.npy", mmap_mode="r")
    Hs = np.load(wdir / "homographies.npy")
    tt = np.load(wdir / "t.npy")
    clip = core.Clip(wdir, tt, Hs, gray, np.load(wdir / "flow_half.npy", mmap_mode="r"))
    stack, vfrac, mimg = core.stabilize(clip, frames=lambda i: gray[i], keep_lowpass=True)
    mean_gray = mimg[0].cpu().numpy()
    led = led_in_window(sdir, wdir, sdir.name)
    print(f"\n{sdir.name}: window {tt[-1]:.2f} s, LED in window ref {None if led is None else tuple(round(v,1) for v in led)} "
          f"(built + stabilized in {time.time()-t0:.0f}s)", flush=True)
    res = {}
    for rate in (1.0, 12.3):
        for mn in ["ols_z", "gls-shape", *a.models.split(",")]:
            t1 = time.time()
            if mn.startswith("learned"):
                import learned
                det = learned.load(ROOT / "models" / "trained" / mn, mean_gray, Hs, name=mn, hz=rate)
                det.k_target, det.k_decoy = a.kt, a.kd
                out = det(stack, vfrac, tt)
            elif mn == "gls-shape":
                out = registry.get(mn, hz=rate, Hs=Hs)(stack, vfrac, tt)
            else:
                out = registry.get(mn, hz=rate)(stack, vfrac, tt)
                out.update(sd.calibrate(out["score"], vfrac >= 0.5, float(tt[-1])))
            # learned maps are sparse (one candidate per 11x11 neighbourhood): read a wider window
            r = score_at(out, vfrac, led, r=8 if mn.startswith("learned") else 4) if led is not None else None
            key = f"{mn}@{rate:g}Hz"
            res[key] = r
            if r:
                print(f"   {key:22s} LED {r['score']:8.2f} rank {r['rank']:5d} margin {r['margin']:+7.2f} "
                      f"FA {r['fa_per_mpxs'] if r['fa_per_mpxs'] is None else round(r['fa_per_mpxs'],4)}  "
                      f"top hit {r['top_dist']:6.1f} px from LED  ({time.time()-t1:.0f}s)", flush=True)
            del out
            torch.cuda.empty_cache()
            core.throttle()
    results[sdir.name] = dict(led=led, **res)
    del stack
    torch.cuda.empty_cache()
    json.dump(results, open(root / "night_learned.json", "w"), indent=1, default=float)
print("ALLDONE")
