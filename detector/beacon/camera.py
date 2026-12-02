"""The OV9281 flight camera as a pinhole model, plus LED blob rendering and centroiding.
Shared by the PnP and descent studies."""
from __future__ import annotations

import cv2
import numpy as np

FX, W, H = 914.0, 1280, 800                     # focal length (px) for a 70 deg HFOV, 1280x800 image
K = np.array([[FX, 0, W / 2], [0, FX, H / 2], [0, 0, 1]])
PIX = 3e-6                                      # pixel pitch (m)
FL = FX * PIX                                   # focal length (m), about 2.74 mm


def rot(roll: float, pitch: float, yaw: float) -> np.ndarray:
    """Rotation matrix: yaw about z, then roll about x, then pitch about y (radians)."""
    return cv2.Rodrigues(np.array([0.0, 0, yaw]))[0] @ cv2.Rodrigues(np.array([roll, 0, 0]))[0] @ \
        cv2.Rodrigues(np.array([0, pitch, 0]))[0]


def blur_sigma(height_m: float, focus_m: float, fnum: float, optics_px: float = 0.8) -> float:
    """Blob size (Gaussian sigma, px): optical blur combined with thin-lens defocus.
    The blur circle's diameter is aperture x focal length x |1/h - 1/focus| on the sensor."""
    defocus_px = (FL / fnum) * FL * abs(1 / height_m - 1 / focus_m) / PIX
    return float(np.hypot(optics_px, defocus_px / 2.5))


def render_blob(u: float, v: float, sigma: float, amp: float, blur_vec):
    """Gaussian blob of peak `amp` at (u, v), smeared along `blur_vec` (motion during exposure).
    Returns (patch, x0, y0): the patch and its top-left pixel."""
    rad = int(np.ceil(3 * sigma + np.abs(blur_vec).max() + 3))
    x0, y0 = int(round(u)) - rad, int(round(v)) - rad
    yy, xx = np.mgrid[y0:y0 + 2 * rad + 1, x0:x0 + 2 * rad + 1].astype(np.float64)
    img = np.zeros_like(xx)
    for t in np.linspace(-0.5, 0.5, 9):              # 9 positions along the motion segment
        img += np.exp(-((xx - u - t * blur_vec[0]) ** 2 + (yy - v - t * blur_vec[1]) ** 2) / (2 * sigma ** 2))
    return img * amp / 9, x0, y0


def saturate(img: np.ndarray, background: float = 20.0) -> np.ndarray:
    """Clip at 255 DN over a flat background, as the 8-bit sensor does."""
    return np.minimum(img + background, 255) - background


def centroid(img: np.ndarray, x0: int, y0: int, noise: float):
    """Intensity-weighted centroid above a threshold (30% of peak, at least 4x noise).
    Returns (x, y, pixel count) in image coordinates, or None if nothing is above threshold."""
    thr = max(img.max() * 0.3, 4 * noise)
    m = img > thr
    if m.sum() == 0:
        return None
    w = (img - thr) * m
    yy, xx = np.mgrid[0:img.shape[0], 0:img.shape[1]]
    return x0 + (w * xx).sum() / w.sum(), y0 + (w * yy).sum() / w.sum(), int(m.sum())
