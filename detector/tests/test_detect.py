"""End-to-end checks on synthetic clips (no real footage needed). Run from detector/: pytest -q"""
import numpy as np
import pytest

from beacon import codes, synth
from beacon.detect import detect


@pytest.mark.parametrize("mode", ["sq1", "sq12", "mseq63"])
def test_finds_faint_led_in_swaying_clip(tmp_path, mode):
    """A 6 DN LED (3x the noise) is the top candidate, within 1 px, and beats every decoy."""
    path = tmp_path / f"{mode}.mkv"
    truth = synth.make_clip(path, codes.firmware(mode), seconds=6, amp=6.0)
    best = detect(path, [mode], top=3, log=lambda *_: None)["modes"][mode]["candidates"][0]
    assert np.hypot(best["x"] - truth[0], best["y"] - truth[1]) <= 1.0
    assert best["margin"] > 0


def test_no_beacon_no_detection(tmp_path):
    """Without an LED, nothing beats the decoys by a clear margin."""
    path = tmp_path / "empty.mkv"
    synth.make_clip(path, codes.firmware("sq1"), seconds=6, amp=0.0)
    best = detect(path, ["sq1"], top=1, log=lambda *_: None)["modes"]["sq1"]["candidates"][0]
    assert best["margin"] < 3
