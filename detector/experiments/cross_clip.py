"""Map detections between clips of the same scene, and score each clip at the beacon's
known location (no look-elsewhere: one pre-specified position per clip).

Each stream_detect.py output has its own reference frame. Their mean images are
registered to a common reference with ORB + RANSAC homography; the beacon position from
a trusted clip is mapped into every other clip and the detector maps are read there.

usage: cross_clip.py ROOT REF_DIR REF_X REF_Y
  ROOT     folder holding the per-clip output folders
  REF_DIR  output folder of the trusted clip (its LED at REF_X, REF_Y)
"""
import json
import sys
from pathlib import Path

import cv2
import numpy as np

root, refd, rx, ry = Path(sys.argv[1]), Path(sys.argv[2]), float(sys.argv[3]), float(sys.argv[4])


def img(d):
    m = np.load(d / "mean_img.npy")
    return np.clip(m, 0, 255).astype(np.uint8)


orb = cv2.ORB_create(8000, fastThreshold=7)
bf = cv2.BFMatcher(cv2.NORM_HAMMING, crossCheck=True)
R = img(refd)
kr, dr = orb.detectAndCompute(R, None)
rows = []
for d in sorted(p for p in root.iterdir() if (p / "summary.json").exists()):
    M = img(d)
    k, des = orb.detectAndCompute(M, None)
    m = bf.match(des, dr)
    src = np.float32([k[x.queryIdx].pt for x in m])
    dst = np.float32([kr[x.trainIdx].pt for x in m])
    Hc, inl = cv2.findHomography(src, dst, cv2.RANSAC, 3.0)          # clip -> ref
    p = np.linalg.solve(Hc, np.array([rx, ry, 1.0]))                  # ref LED -> clip
    x, y = p[0] / p[2], p[1] / p[2]
    ix, iy = int(round(x)), int(round(y))
    summ = json.load(open(d / "summary.json"))
    row = dict(clip=d.name, inliers=int(inl.sum()), led_in_clip=(round(x, 1), round(y, 1)))
    vf = np.load(d / "vfrac.npy").astype(np.float32)
    H, W = vf.shape
    if not (5 <= ix < W - 5 and 5 <= iy < H - 5):
        row["note"] = "predicted LED position outside this clip's reference frame"
        rows.append(row)
        continue
    row["coverage"] = round(float(vf[iy, ix]), 3)
    for rate in summ["rates"]:
        for k_ in ("ols", "olsn"):
            z = np.load(d / f"z_{k_}_{rate}Hz.npy").astype(np.float32)
            fa = np.load(d / f"fa_{k_}_{rate}Hz.npy")
            win = z[0, iy - 4:iy + 5, ix - 4:ix + 5]
            j = np.unravel_index(np.argmax(win), win.shape)
            row[f"{k_}@{rate}Hz"] = dict(score=round(float(win.max()), 2),
                                         decoy_max=round(summ["rates"][rate][k_]["decoy_max"], 2),
                                         fa_per_mpxs=float(fa[iy - 4 + j[0], ix - 4 + j[1]]),
                                         top_hit=summ["rates"][rate][k_]["top"][0])
    rows.append(row)
for r in rows:
    print(f"\n{r['clip']}  (registration inliers {r['inliers']}; LED predicted at {r['led_in_clip']}"
          + (f", coverage {r['coverage']})" if "coverage" in r else ")"))
    if "note" in r:
        print("   " + r["note"])
        continue
    for rate in ("1", "12.3"):
        a = r.get(f"olsn@{rate}Hz")
        b = r.get(f"ols@{rate}Hz")
        if a:
            th = a["top_hit"]
            dist = np.hypot(th["x"] - r["led_in_clip"][0], th["y"] - r["led_in_clip"][1])
            print(f"   {rate:>4s} Hz: at LED  ols {b['score']:7.2f} (decoy max {b['decoy_max']:6.2f})  "
                  f"olsn {a['score']:6.2f} (decoy max {a['decoy_max']:5.2f})  FA {a['fa_per_mpxs']:.3g}/Mpx.s;  "
                  f"whole-frame top hit {dist:5.1f} px from the LED")
json.dump(rows, open(root / "cross_clip.json", "w"), indent=1, default=float)
