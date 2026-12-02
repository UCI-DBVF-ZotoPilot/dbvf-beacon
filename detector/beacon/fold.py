"""Epoch folding: find pixels that blink with a known waveform.

For each candidate waveform, every pixel's brightness is added into phase bins of the waveform's
period ("folding", as in pulsar timing). Noise averages out over many periods; a beacon leaves a
profile shaped like its waveform. The folded profile is then correlated with the waveform at every
cyclic shift (one FFT), giving a z-score per pixel: the matched filter for a known signal in noise.

Decoys show how high noise alone scores on this clip, so a candidate counts only if it beats
every decoy:
- square waves: the same wave at rates where no beacon blinks (x0.71, x0.83, ...), folded separately;
- codes: random balanced codes of the same length, scored on the same fold (an m-sequence barely
  correlates with them, while a rate-scaled copy of the code still would).
"""
from __future__ import annotations

import cv2
import numpy as np
import scipy.fft as sfft

from .codes import Waveform

DECOY_FACTORS = (0.71, 0.83, 1.21, 1.37, 1.53)   # not harmonics or sub-harmonics of the target rate


def high_pass(img: np.ndarray, valid: np.ndarray, sigma: float = 4.0) -> np.ndarray:
    """Subtract a blurred copy so only point-like detail remains. The blur ignores invalid pixels
    (normalised convolution), so frame edges do not leak in."""
    m = valid.astype(np.float32)
    low = cv2.GaussianBlur(img * m, (0, 0), sigma) / np.maximum(cv2.GaussianBlur(m, (0, 0), sigma), 1e-3)
    return (img - low) * m


class Folder:
    """Per-pixel phase-folded sums for one waveform."""

    def __init__(self, wave: Waveform, shape: tuple[int, int], bins: int | None = None):
        self.wave = wave
        # one bin per chip for codes; 20 bins per period for square waves
        self.bins = bins or (len(wave.chips) if len(wave.chips) > 2 else 20)
        self.sum = np.zeros((self.bins, *shape), np.float32)
        self.count = np.zeros(self.bins, np.int64)          # frames per bin

    def add(self, t: float, x: np.ndarray) -> None:
        b = int((t / self.wave.period) % 1.0 * self.bins)
        self.sum[b] += x
        self.count[b] += 1

    def score(self, sum_sq: np.ndarray, n_frames: int, template: np.ndarray | None = None):
        """z-score map (max over cyclic shifts) and the best shift (in bins) per pixel.
        `template` (one value per bin) defaults to this folder's own waveform.

        profile p_b = bin mean. Correlating p with the zero-mean template c at shift s gives
        C_s = sum_b c_(b-s) p_b, whose noise variance is sigma^2 * sum_b c_b^2 / n_b.
        sigma^2 is the pixel's variance left after removing everything periodic at this period."""
        n = np.maximum(self.count, 1).astype(np.float32)[:, None, None]
        c = self.wave.profile(self.bins) if template is None else np.asarray(template, np.float64)
        c = c - c.mean()
        c_hat = np.conj(sfft.rfft(c)).astype(np.complex64)[:, None, None]
        template_var = float((c * c / np.maximum(self.count, 1)).sum())
        z_max = np.empty(sum_sq.shape, np.float32)
        z_arg = np.empty(sum_sq.shape, np.int32)
        for r in range(0, sum_sq.shape[0], 64):                  # blocks of rows bound the memory
            p = self.sum[:, r:r + 64] / n
            corr = sfft.irfft(sfft.rfft(p, axis=0, workers=-1) * c_hat, n=self.bins, axis=0, workers=-1)
            resid = np.maximum(sum_sq[r:r + 64] - (n * p * p).sum(0), 1e-6)
            noise = np.sqrt(resid / max(n_frames - self.bins, 1) * template_var)
            z = corr / noise
            z_max[r:r + 64], z_arg[r:r + 64] = z.max(0), z.argmax(0)
        return z_max, z_arg


def decoy_codes(length: int, n: int = len(DECOY_FACTORS), seed: int = 0) -> list[np.ndarray]:
    """Random balanced on/off codes of `length` chips (the null for coded waveforms)."""
    rng = np.random.default_rng(seed)
    return [rng.permutation(np.arange(length) < (length + 1) // 2).astype(np.float64) for _ in range(n)]


def robust_standardize(z: np.ndarray, valid: np.ndarray) -> np.ndarray:
    """(z - median) / (1.4826 * MAD) over valid pixels, so target and decoy maps are comparable."""
    v = z[valid]
    med = np.median(v)
    mad = 1.4826 * np.median(np.abs(v - med))
    return np.where(valid, (z - med) / max(mad, 1e-6), 0.0)


def peaks(score: np.ndarray, k: int, radius: int = 10) -> list[tuple[int, int, float]]:
    """Top-k local maxima (x, y, value), at least `radius` px apart."""
    dil = cv2.dilate(score.astype(np.float32), np.ones((2 * radius + 1, 2 * radius + 1), np.uint8))
    ys, xs = np.nonzero((score == dil) & (score > 0))
    order = np.argsort(-score[ys, xs])
    out = []
    for j in order:
        x, y = int(xs[j]), int(ys[j])
        if all(abs(x - a) > radius or abs(y - b) > radius for a, b, _ in out):
            out.append((x, y, float(score[y, x])))
            if len(out) == k:
                break
    return out
