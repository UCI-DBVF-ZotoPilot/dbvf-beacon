"""Register every frame to a reference frame (ORB features + RANSAC homography).

Writes WORK/homographies.npy (frame i full-res -> reference full-res) and
WORK/motion.npy (where each frame's centre lands in the reference, px), and
prints the sway range and the dominant sway frequencies.

usage: register.py WORK [--ref INDEX]
"""
import argparse
from pathlib import Path

import cv2
import numpy as np

ap = argparse.ArgumentParser()
ap.add_argument("work")
ap.add_argument("--ref", type=int, default=None, help="reference frame index (default: middle)")
args = ap.parse_args()
work = Path(args.work)
gray = np.load(work / "gray.npy", mmap_mode="r")
t = np.load(work / "t.npy")
F, H, W = gray.shape
REF = F // 2 if args.ref is None else args.ref
SCALE = 0.5  # features on half-res frames: faster, plenty of texture outdoors

orb = cv2.ORB_create(6000, fastThreshold=10)
bf = cv2.BFMatcher(cv2.NORM_HAMMING, crossCheck=True)


def feats(g):
    small = cv2.resize(np.asarray(g), None, fx=SCALE, fy=SCALE, interpolation=cv2.INTER_AREA)
    return orb.detectAndCompute(small, None)


kr, dr = feats(gray[REF])
S = np.diag([SCALE, SCALE, 1.0])
Sinv = np.linalg.inv(S)
Hs = np.zeros((F, 3, 3))
inl = np.zeros(F)
for i in range(F):
    k, d = feats(gray[i])
    m = bf.match(d, dr)
    src = np.float32([k[x.queryIdx].pt for x in m])
    dst = np.float32([kr[x.trainIdx].pt for x in m])
    Hm, mask = cv2.findHomography(src, dst, cv2.RANSAC, 2.0, maxIters=5000, confidence=0.999)
    Hs[i] = Sinv @ Hm @ S
    inl[i] = mask.sum()
    if i % 100 == 0:
        print("registered", i, flush=True)
np.save(work / "homographies.npy", Hs)
print(f"reference frame {REF} (t={t[REF]-t[0]:.2f}s); RANSAC inliers min {inl.min():.0f} median {np.median(inl):.0f}")

c = np.array([W / 2, H / 2, 1.0])
mc = np.array([(h @ c)[:2] / (h @ c)[2] for h in Hs])
np.save(work / "motion.npy", mc)
print(f"sway range x {np.ptp(mc[:, 0]):.1f} px, y {np.ptp(mc[:, 1]):.1f} px")
fps = (F - 1) / (t[-1] - t[0])
m0 = mc - mc.mean(0)
pw = (np.abs(np.fft.rfft(m0, axis=0)) ** 2).sum(1)
fr = np.fft.rfftfreq(F, 1 / fps)
top = np.argsort(pw[1:])[::-1][:5] + 1
print("sway power peaks (Hz : relative):", ", ".join(f"{fr[k]:.2f}:{pw[k]/pw[top[0]]:.2f}" for k in top))
