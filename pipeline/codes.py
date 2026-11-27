"""Beacon waveforms: square waves, Manchester, m-sequences, Gold codes, and what a camera
actually records from them (exposure integration, rolling-shutter row offsets).

A waveform is described by a chip sequence (0/1 values), a chip rate (chips/s) and a
start phase; it repeats with period len(chips) / chip_rate seconds.

- square(f, duty): chips [1, 0] at 2*f chips/s for 50% duty.
- mseq(n, taps): maximal-length LFSR sequence of length 2^n - 1 (balanced to within one
  chip; circular autocorrelation -1/N off-peak), the classic detection code (GPS uses
  Gold codes built from two m-sequences).
- gold(n, k): k-th Gold code of length 2^n - 1 (pairs with low cross-correlation, so
  several LEDs can carry distinguishable codes at the same time).
- manchester(bits): each bit -> two chips (1 -> [1,0], 0 -> [0,1]); a transition in every
  bit, no DC content, spectrum pushed up towards the chip rate.

`camera_sample` gives the fraction of each exposure during which the LED is ON (global
shutter: the same instant for every row; rolling shutter: a per-row delay).
"""
from __future__ import annotations

import numpy as np

# primitive feedback taps (Fibonacci LFSR, 1-based bit positions) for 2^n - 1 sequences
TAPS = {5: (5, 3), 6: (6, 5), 7: (7, 6), 8: (8, 6, 5, 4), 9: (9, 5), 10: (10, 7)}
# preferred pairs for Gold codes (second polynomial)
GOLD_PAIR = {5: ((5, 3), (5, 4, 3, 2)), 6: ((6, 5), (6, 5, 3, 2)), 7: ((7, 6), (7, 6, 5, 4))}


def mseq(n, taps=None, seed=1):
    taps = taps or TAPS[n]
    N = 2 ** n - 1
    reg = [(seed >> i) & 1 for i in range(n)] or [1] * n
    if not any(reg):
        reg[0] = 1
    out = np.zeros(N, np.uint8)
    for i in range(N):
        out[i] = reg[-1]
        fb = 0
        for t in taps:
            fb ^= reg[t - 1]
        reg = [fb] + reg[:-1]
    return out


def gold(n, k):
    a = mseq(n, GOLD_PAIR[n][0])
    b = mseq(n, GOLD_PAIR[n][1])
    if k == 0:
        return a
    if k == 1:
        return b
    return a ^ np.roll(b, k - 2)


def manchester(bits):
    bits = np.asarray(bits, np.uint8)
    return np.stack([bits, 1 - bits], 1).reshape(-1)


def square(f, duty=0.5, chips=20):
    """square wave as a chip sequence of `chips` chips per period (duty in chips)."""
    on = int(round(duty * chips))
    return np.r_[np.ones(on, np.uint8), np.zeros(chips - on, np.uint8)], f * chips


class Waveform:
    def __init__(self, chips, chip_rate, phase=0.0, name=""):
        self.chips = np.asarray(chips, np.float64)
        self.rate = float(chip_rate)
        self.phase = float(phase)          # in periods (0..1)
        self.name = name

    @property
    def period(self):
        return len(self.chips) / self.rate

    def level(self, t):
        """instantaneous ON(1)/OFF(0) at times t."""
        k = np.floor((np.asarray(t) / self.period + self.phase) % 1.0 * len(self.chips)).astype(int)
        return self.chips[k % len(self.chips)]

    def exposure_fraction(self, t0, exp, n=16):
        """fraction of [t0, t0+exp] spent ON (n-point sub-sampling of the exposure)."""
        t0 = np.asarray(t0, np.float64)
        s = t0[..., None] + exp * (np.arange(n) + 0.5) / n
        return self.level(s).mean(-1)

    def template(self, bins, exp=0.0):
        """mean recorded level per phase bin over one period (exposure-integrated)."""
        c = (np.arange(bins) + 0.5) / bins * self.period
        if exp > 0:
            return self.exposure_fraction(c - self.phase * self.period, exp)
        return self.level(c - self.phase * self.period)


def camera_sample(wave, t_frames, exp, row_frac=None, readout=0.0):
    """recorded ON fraction per frame (and per row for a rolling shutter: row r starts
    its exposure readout*row_frac later)."""
    t = np.asarray(t_frames, np.float64)
    if row_frac is None or readout == 0:
        return wave.exposure_fraction(t, exp)
    return wave.exposure_fraction(t[:, None] + readout * np.asarray(row_frac)[None, :], exp)


def library(seed=0):
    """the waveforms compared in the simulation study (chip rates <= 25 chips/s)."""
    m63 = mseq(6)
    m31 = mseq(5)
    return {
        "square_1Hz": Waveform(*square(1.0), name="square 1 Hz"),
        "square_12.3Hz": Waveform(*square(12.3), name="square 12.3 Hz"),
        "mseq63_25cps": Waveform(m63, 25.0, name="m-sequence 63 @ 25 chips/s"),
        "manch_mseq31_25cps": Waveform(manchester(m31), 25.0, name="Manchester(m-seq 31) @ 25 chips/s"),
    }


def spectrum(wave, fs=100.0, T=60.0):
    """power spectrum of the sampled waveform (for docs/plots)."""
    t = np.arange(0, T, 1 / fs)
    x = wave.level(t) - wave.level(t).mean()
    P = np.abs(np.fft.rfft(x)) ** 2
    return np.fft.rfftfreq(len(t), 1 / fs), P / P.sum()
