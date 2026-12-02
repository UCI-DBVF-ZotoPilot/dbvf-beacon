"""Blink waveforms: square waves, m-sequences, Manchester and Gold codes.

A waveform is a repeating list of on/off chips sent at a chip rate. The sequences here match the
beacon firmware (device/firmware/esp32_beacon/main/beacon_main.c) bit for bit, and `firmware()`
returns the waveform for a firmware mode name, so the detector looks for exactly what the beacon sends.
"""
from __future__ import annotations

import numpy as np

# Feedback taps (1-based bit positions) of maximal-length LFSRs, as in the firmware.
TAPS = {5: (5, 3), 6: (6, 5)}
GOLD_PAIR_6 = ((6, 5), (6, 5, 3, 2))       # preferred pair: the two m-sequences behind the Gold codes


def mseq(n: int, taps=None) -> np.ndarray:
    """Maximal-length sequence of 2**n - 1 chips from a Fibonacci LFSR seeded with 1.
    Balanced to within one chip, with a flat circular autocorrelation: easy to find in noise."""
    taps = taps or TAPS[n]
    reg, out = 1, np.zeros(2 ** n - 1, np.uint8)
    for i in range(len(out)):
        out[i] = (reg >> (n - 1)) & 1
        fb = 0
        for t in taps:
            fb ^= (reg >> (t - 1)) & 1
        reg = ((reg << 1) | fb) & ((1 << n) - 1)
    return out


def gold(k: int) -> np.ndarray:
    """k-th Gold code of length 63 (k = 0, 1: the two base m-sequences). Different k have low
    cross-correlation, so several beacons can be told apart."""
    a, b = mseq(6, GOLD_PAIR_6[0]), mseq(6, GOLD_PAIR_6[1])
    return a if k == 0 else b if k == 1 else a ^ np.roll(b, k - 2)


def manchester(bits) -> np.ndarray:
    """Each bit becomes two chips (1 -> 1,0 and 0 -> 0,1): a transition in every bit, no DC."""
    bits = np.asarray(bits, np.uint8)
    return np.stack([bits, 1 - bits], 1).reshape(-1)


class Waveform:
    """A periodic on/off pattern: `chips` (0/1) sent at `rate` chips per second."""

    def __init__(self, chips, rate: float, name: str = ""):
        self.chips = np.asarray(chips, np.float64)
        self.rate = float(rate)
        self.name = name

    @property
    def period(self) -> float:
        return len(self.chips) / self.rate

    def level(self, t) -> np.ndarray:
        """On (1) or off (0) at times t (seconds)."""
        k = np.floor(np.asarray(t, np.float64) * self.rate).astype(np.int64)
        return self.chips[k % len(self.chips)]

    def exposure(self, t, exposure_s: float, n: int = 16) -> np.ndarray:
        """Fraction of each exposure [t, t + exposure_s] spent on (what a camera frame records)."""
        s = np.asarray(t, np.float64)[..., None] + exposure_s * (np.arange(n) + 0.5) / n
        return self.level(s).mean(-1)

    def profile(self, bins: int) -> np.ndarray:
        """Mean level in each of `bins` equal phase bins of one period (the folding template)."""
        edges = np.arange(bins * 8) / (bins * 8) * self.period          # 8 samples per bin
        return self.level(edges).reshape(bins, 8).mean(1)

    def scaled(self, factor: float) -> "Waveform":
        """Same chips, rate x factor (decoys: same shape at a rate where no beacon blinks)."""
        return Waveform(self.chips, self.rate * factor, f"{self.name} x{factor:g}")


def square(freq: float) -> Waveform:
    """50% duty square wave at `freq` Hz."""
    return Waveform([1, 0], 2 * freq, f"square {freq:g} Hz")


def firmware(mode: str, rate: float = 25.0, pad: int = 2) -> Waveform:
    """Waveform for a firmware mode name: sq1, sq12, mseq63, manch31, gold (pad = Gold index)."""
    if mode == "sq1":
        return square(1.0)
    if mode == "sq12":
        return square(12.3)
    if mode == "mseq63":
        return Waveform(mseq(6), rate, f"m-sequence 63 @ {rate:g} chips/s")
    if mode == "manch31":
        return Waveform(manchester(mseq(5)), rate, f"Manchester m-seq 31 @ {rate:g} chips/s")
    if mode == "gold":
        return Waveform(gold(pad), rate, f"Gold {pad} @ {rate:g} chips/s")
    raise ValueError(f"unknown mode {mode!r}; use sq1, sq12, mseq63, manch31 or gold")
