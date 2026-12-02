"""Remove camera sway: map every frame onto one reference frame so a ground point keeps one pixel.

Two standard OpenCV steps:
1. Homography (ORB features + MAGSAC). Exact for a rotating camera or a flat scene.
2. Residual dense optical flow (DIS) for what the homography misses (parallax, wind in plants).
Both are combined into one resampling per frame, so the image is interpolated only once.
"""
from __future__ import annotations

import cv2
import numpy as np

SCALE = 0.5            # features and flow are computed at half resolution (faster, and enough)


def _half(gray):
    return cv2.resize(gray, None, fx=SCALE, fy=SCALE, interpolation=cv2.INTER_AREA)


def _scaled(Hm):
    """Convert a half-resolution homography to full resolution."""
    S = np.diag([SCALE, SCALE, 1.0])
    return np.linalg.inv(S) @ Hm @ S


class Registration:
    """Homographies from every frame to the reference frame (the middle one)."""

    def __init__(self, reference: np.ndarray, n_features: int = 6000):
        self.ref = reference
        self.orb = cv2.ORB_create(n_features, fastThreshold=10)
        self.matcher = cv2.BFMatcher(cv2.NORM_HAMMING, crossCheck=True)
        self.ref_kp, self.ref_desc = self.orb.detectAndCompute(_half(reference), None)
        self.flow = cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_MEDIUM)
        self.ref_half = _half(reference)

    def homography(self, gray: np.ndarray, min_inliers: int = 30):
        """Frame -> reference homography (full resolution), or None if it is unreliable."""
        kp, desc = self.orb.detectAndCompute(_half(gray), None)
        if desc is None or len(kp) < 12:
            return None
        matches = [m for m in self.matcher.match(desc, self.ref_desc) if m.distance < 64]
        if len(matches) < 12:
            return None
        src = np.float32([kp[m.queryIdx].pt for m in matches])
        dst = np.float32([self.ref_kp[m.trainIdx].pt for m in matches])
        Hm, inliers = cv2.findHomography(src, dst, cv2.USAC_MAGSAC, 2.0, maxIters=5000, confidence=0.999)
        if Hm is None or inliers.sum() < min_inliers:
            return None
        return _scaled(Hm)

    def warp(self, gray: np.ndarray, Hm: np.ndarray):
        """Resample `gray` into the reference frame. Returns (image float32, valid mask)."""
        h, w = self.ref.shape
        # residual flow between the reference and the homography-warped frame (half resolution)
        S = np.diag([SCALE, SCALE, 1.0])
        warped_half = cv2.warpPerspective(_half(gray), S @ Hm @ np.linalg.inv(S), self.ref_half.shape[::-1])
        flow = self.flow.calc(self.ref_half, warped_half, None)
        flow = cv2.resize(cv2.GaussianBlur(flow, (0, 0), 2), (w, h)) / SCALE        # full-res pixels
        # reference pixel x shows raw pixel H^-1 (x + flow(x)): one combined resampling
        ys, xs = np.mgrid[0:h, 0:w].astype(np.float32)
        pts = np.dstack([xs + flow[..., 0], ys + flow[..., 1]]).reshape(-1, 1, 2)
        raw = cv2.perspectiveTransform(pts, np.linalg.inv(Hm)).reshape(h, w, 2)
        mx, my = raw[..., 0], raw[..., 1]
        img = cv2.remap(gray.astype(np.float32), mx, my, cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT)
        valid = (mx >= 0) & (mx <= gray.shape[1] - 1) & (my >= 0) & (my <= gray.shape[0] - 1)
        return img, valid


def fill_gaps(Hs: list) -> np.ndarray:
    """Replace unreliable (None) homographies by the nearest reliable one."""
    good = [i for i, Hm in enumerate(Hs) if Hm is not None]
    if not good:
        raise RuntimeError("registration failed on every frame (too little texture?)")
    return np.array([Hm if Hm is not None else Hs[min(good, key=lambda g: abs(g - i))] for i, Hm in enumerate(Hs)])
