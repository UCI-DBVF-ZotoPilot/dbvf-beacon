"""Decode the MP4 to a numpy cache (gray + BGR) and dump a few preview frames."""
import sys
from pathlib import Path

import av
import cv2
import numpy as np

src, out = sys.argv[1], Path(sys.argv[2])
out.mkdir(parents=True, exist_ok=True)
c = av.open(src)
s = c.streams.video[0]
grays, bgrs, pts = [], [], []
for f in c.decode(s):
    bgr = f.to_ndarray(format="bgr24")
    bgrs.append(bgr)
    grays.append(cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY))
    pts.append(float(f.pts * s.time_base))
order = np.argsort(pts)
gray = np.stack([grays[i] for i in order])
bgr = np.stack([bgrs[i] for i in order])
t = np.array(pts)[order]
np.save(out / "gray.npy", gray)
np.save(out / "bgr.npy", bgr)
np.save(out / "t.npy", t)
print("frames", gray.shape, "t0", t[0], "t1", t[-1])
print("global mean per frame: min %.2f max %.2f" % (gray.mean((1, 2)).min(), gray.mean((1, 2)).max()))
# consecutive-frame difference: an exact duplicate would show ~0
d = np.abs(np.diff(gray[:, ::4, ::4].astype(np.int16), axis=0)).mean((1, 2))
print("consecutive mean abs diff: min %.3f median %.3f max %.3f" % (d.min(), np.median(d), d.max()))
print("near-duplicates (<0.2):", int((d < 0.2).sum()))
for i in (0, len(t) // 2, len(t) - 1):
    cv2.imwrite(str(out / f"frame_{i:04d}.png"), bgr[i])
