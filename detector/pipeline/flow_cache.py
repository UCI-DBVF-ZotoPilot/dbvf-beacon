"""Cache residual dense flow (after homography) for every frame, half-res float16.

flow[i](x) is such that frame i sampled at H_i^-1 (x + flow(x)) aligns to the reference.
"""
import sys
from pathlib import Path

import cv2
import numpy as np

work = Path(sys.argv[1])
gray = np.load(work / "gray.npy", mmap_mode="r")
Hs = np.load(work / "homographies.npy")
F, H, W = gray.shape
REF = F // 2
ref_g = np.asarray(gray[REF])
dis = cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_MEDIUM)
out = np.lib.format.open_memmap(work / "flow_half.npy", mode="w+", dtype=np.float16,
                                shape=(F, H // 2, W // 2, 2))
for i in range(F):
    wg = cv2.warpPerspective(np.asarray(gray[i]), Hs[i], (W, H), flags=cv2.INTER_LINEAR)
    fl = dis.calc(ref_g, wg, None)
    for c in range(2):
        fl[..., c] = cv2.GaussianBlur(fl[..., c], (0, 0), 4)
    out[i] = cv2.resize(fl, (W // 2, H // 2), interpolation=cv2.INTER_AREA).astype(np.float16)
    if i % 100 == 0:
        print("flow", i, flush=True)
out.flush()
print("flow cache done", out.shape)
