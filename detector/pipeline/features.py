"""Per-candidate features of a blinking-point hypothesis (x, y, f, phase).

Used by the Phase 1 feature study and as inputs to the learned detector. Everything is
computed from a single-channel stabilized, high-passed video X (F, H, W) on the GPU
(e.g. core.channel_mix(stack, w).view(F, H, W)).

Feature list (all frequency-relative, so a hit at a decoy frequency can be compared
with an LED at the target frequency):
  z_ols            OLS matched-filter z of the hypothesis (as gpu_detect.py)
  onoff            ON-OFF amplitude (DN) of the square-wave fit
  a1_snr, a3_snr   SNR of the 1st / 3rd harmonic (least squares, own residual)
  h3_ratio         |A3|/|A1|  (square wave 1/3, sinusoid 0)
  even_ratio       (|A2|+|A4|)/|A1|  (50% square wave ~0)
  h3_phase_cos     cos(arg A3 - 3 arg A1 - pi)  (+1 for a square wave)
  sq_fit_gain      fraction of the harmonic-model power that the square-wave shape explains
  frac_positive    fraction of full cycles with ON > OFF
  cycle_cv         std/mean of the per-cycle ON-OFF steps
  phase_coherence  |sum c_k| / sum |c_k| of per-cycle complex demodulates
  area_halfmax     px in the connected half-max blob of the ON-OFF map (31x31)
  compactness      peak / mean |ON-OFF| in the 6-15 px annulus
  peak_offset      distance from the candidate to the ON-OFF map max (px)
  r2_shift         residual variance explained by local misregistration (LK shift)
  shift_rms        RMS local misregistration (px)
  r2_motion        residual variance explained by camera position + velocity
  lag1             lag-1 autocorrelation of the residual
  kurt             kurtosis of the residual
  spec_peak        power in +/-0.1 Hz of f over the median power in 0.4-1.6 f (own spectrum)
  grad             local gradient magnitude of the mean image (DN/px)
  bright           local brightness of the mean image (DN)
"""
from __future__ import annotations

import cv2
import numpy as np
import torch

import core

FEATURES = ["z_ols", "onoff", "a1_snr", "a3_snr", "h3_ratio", "even_ratio", "h3_phase_cos", "sq_fit_gain",
            "frac_positive", "cycle_cv", "phase_coherence", "area_halfmax", "compactness", "peak_offset",
            "r2_shift", "shift_rms", "r2_motion", "lag1", "kurt", "spec_peak", "grad", "bright"]


class FeatureExtractor:
    def __init__(self, X, Q, tt, mean_gray, motion=None):
        """X (F,H,W) torch on GPU; Q (F,p) torch; mean_gray (H,W) numpy; motion (F,2) or None."""
        self.X, self.tt = X, np.asarray(tt)
        self.F, self.H, self.W = X.shape
        self.Qn = Q.cpu().numpy()
        self.p = self.Qn.shape[1]
        self.fps = (self.F - 1) / (self.tt[-1] - self.tt[0])
        gs = cv2.GaussianBlur(mean_gray.astype(np.float32), (0, 0), 1.5)
        self.gmag = np.hypot(cv2.Sobel(gs, cv2.CV_32F, 1, 0, ksize=3), cv2.Sobel(gs, cv2.CV_32F, 0, 1, ksize=3)) / 8
        self.bright = cv2.GaussianBlur(mean_gray.astype(np.float32), (0, 0), 3)
        if motion is not None:
            vel = np.gradient(motion, self.tt, axis=0)
            self.motion_reg = self.proj(np.column_stack([motion - motion.mean(0), vel]))
        else:
            self.motion_reg = None
        self.freqs = np.fft.rfftfreq(self.F, 1 / self.fps)

    def proj(self, a):
        return a - self.Qn @ (self.Qn.T @ a)

    def _window(self, x, y, r):
        y0, y1, x0, x1 = max(0, y - r), min(self.H, y + r + 1), max(0, x - r), min(self.W, x + r + 1)
        w = self.X[:, y0:y1, x0:x1].float().cpu().numpy().astype(np.float64)
        return w, y0, x0

    def harmonics(self, x, f, nmax=5):
        cols = []
        for n in range(1, nmax + 1):
            cols += [np.cos(2 * np.pi * n * f * self.tt), np.sin(2 * np.pi * n * f * self.tt)]
        M = self.proj(np.column_stack(cols))
        beta, *_ = np.linalg.lstsq(M, x, rcond=None)
        res = x - M @ beta
        s2 = res @ res / (self.F - self.p - M.shape[1])
        cov = s2 * np.linalg.inv(M.T @ M)
        A = beta[0::2] - 1j * beta[1::2]
        sA = np.sqrt(np.diag(cov)[0::2] + np.diag(cov)[1::2])
        return A, sA, float(((M @ beta) ** 2).sum())

    def local_shift(self, win, cy, cx, core_r=3):
        g = win.mean(0)
        gy, gx = np.gradient(g)
        m = np.ones_like(g, bool)
        m[max(0, cy - core_r):cy + core_r + 1, max(0, cx - core_r):cx + core_r + 1] = False
        A = np.column_stack([gx[m], gy[m]])
        d = -np.linalg.lstsq(A, (win - g)[:, m].T, rcond=None)[0].T
        return self.proj(d)

    @staticmethod
    def r2(x, M):
        beta, *_ = np.linalg.lstsq(M, x, rcond=None)
        return float(1 - ((x - M @ beta) ** 2).sum() / max((x ** 2).sum(), 1e-12))

    def __call__(self, x, y, f, ph):
        tt, F = self.tt, self.F
        win, y0, x0 = self._window(x, y, 20)
        cy, cx = y - y0, x - x0
        flat = win.reshape(F, -1)
        flat = flat - self.Qn @ (self.Qn.T @ flat)
        wo = flat.reshape(win.shape)
        xs = wo[:, cy, cx]
        s = self.proj(core.square_wave(tt, f, ph))
        ss = s @ s
        C = s @ xs / np.sqrt(ss)
        dof = F - self.p - 1
        z = C / np.sqrt(max(xs @ xs - C * C, 1e-12) / dof)
        A, sA, harm_pow = self.harmonics(xs, f)
        a1 = abs(A[0]) + 1e-12
        # per-cycle stats
        cyc = np.floor(tt * f - ph).astype(int)
        on = ((tt * f - ph) % 1.0) < 0.5
        d, cc = [], []
        for q in range(cyc.min(), cyc.max() + 1):
            mk = cyc == q
            if mk.sum() < 0.95 * self.fps / f or not (mk & on).any() or not (mk & ~on).any():
                continue
            d.append(xs[mk & on].mean() - xs[mk & ~on].mean())
            cc.append(np.sum(xs[mk] * np.exp(-2j * np.pi * f * tt[mk])))
        d, cc = np.array(d), np.array(cc)
        # spatial ON-OFF map in 31x31
        r = 15
        sub = wo[:, max(0, cy - r):cy + r + 1, max(0, cx - r):cx + r + 1]
        amap = np.tensordot(s, sub, axes=(0, 0)) / ss
        py, px = cy - max(0, cy - r), cx - max(0, cx - r)
        apk = amap[py, px]
        if apk > 0:
            _, lab = cv2.connectedComponents((amap > 0.5 * apk).astype(np.uint8), connectivity=8)
            area = int((lab == lab[py, px]).sum())
        else:
            area = 0
        rr = np.hypot(*np.mgrid[-py:amap.shape[0] - py, -px:amap.shape[1] - px])
        compact = apk / (np.abs(amap[(rr >= 6) & (rr <= 15)]).mean() + 1e-9)
        my, mx = np.unravel_index(np.argmax(amap), amap.shape)
        dsh = self.local_shift(win, cy, cx)
        P = np.abs(np.fft.rfft(xs)) ** 2
        band = np.abs(self.freqs - f) <= 0.1
        ref = (self.freqs >= 0.4 * f) & (self.freqs <= 1.6 * f) & ~(np.abs(self.freqs - f) <= 0.2)
        sq_pow = (C ** 2)
        return dict(
            z_ols=float(z), onoff=float(C / np.sqrt(ss)), a1_snr=float(a1 / sA[0]), a3_snr=float(abs(A[2]) / sA[2]),
            h3_ratio=float(abs(A[2]) / a1), even_ratio=float((abs(A[1]) + abs(A[3])) / a1),
            h3_phase_cos=float(np.cos(np.angle(A[2]) - 3 * np.angle(A[0]) - np.pi)),
            sq_fit_gain=float(sq_pow / max(harm_pow, 1e-12)),
            frac_positive=float((d > 0).mean()) if len(d) else 0.0,
            cycle_cv=float(min(d.std() / (abs(d.mean()) + 1e-9), 10)) if len(d) else 10.0,
            phase_coherence=float(abs(cc.sum()) / (np.abs(cc).sum() + 1e-12)) if len(cc) else 0.0,
            area_halfmax=float(area), compactness=float(np.clip(compact, -50, 50)),
            peak_offset=float(np.hypot(my - py, mx - px)),
            r2_shift=self.r2(xs, dsh), shift_rms=float(np.sqrt((dsh ** 2).sum(1).mean())),
            r2_motion=self.r2(xs, self.motion_reg) if self.motion_reg is not None else 0.0,
            lag1=float((xs[1:] * xs[:-1]).sum() / max((xs * xs).sum(), 1e-12)),
            kurt=float((xs ** 4).mean() / max((xs ** 2).mean() ** 2, 1e-12)),
            spec_peak=float(P[band].max() / (np.median(P[ref]) + 1e-12)),
            grad=float(self.gmag[y, x]), bright=float(self.bright[y, x]))
