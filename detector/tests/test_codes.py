"""The blink codes have the properties the detector and the firmware rely on."""
import numpy as np

from beacon import codes


def test_mseq_is_balanced_with_flat_autocorrelation():
    m = codes.mseq(6).astype(float) * 2 - 1                    # +-1
    assert len(m) == 63 and m.sum() == 1                       # 32 ones, 31 zeros
    off_peak = [np.dot(m, np.roll(m, s)) for s in range(1, 63)]
    assert set(off_peak) == {-1.0}                             # ideal two-valued autocorrelation


def test_mseq_first_chips_match_firmware():
    # first 16 chips of the firmware's mseq(6, {6, 5}) from seed 1 (beacon_main.c)
    assert codes.mseq(6)[:16].tolist() == [0, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 1, 0, 0, 0, 1]


def test_gold_codes_differ_and_square_wave_period():
    assert not np.array_equal(codes.gold(2), codes.gold(3))
    w = codes.square(1.0)
    assert w.period == 1.0 and w.level([0.25, 0.75]).tolist() == [1.0, 0.0]


def test_profile_of_square_wave_is_half_on():
    p = codes.square(1.0).profile(20)
    assert p[:10].tolist() == [1.0] * 10 and p[10:].tolist() == [0.0] * 10
