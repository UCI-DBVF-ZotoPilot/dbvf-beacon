# detector: find a blinking beacon in shaky video

Python, NumPy, OpenCV and PyAV; runs on a CPU. Part of [dbvf-beacon](../README.md); the beacon it
looks for is in [../device](../device/).

## How it works

1. **Register** ([beacon/register.py](beacon/register.py)): map every frame onto the middle frame so a
   ground point stays on one pixel. An ORB + MAGSAC homography does most of it; DIS optical flow fixes
   the rest. Both are applied as one resampling.
2. **High-pass** ([beacon/fold.py](beacon/fold.py) `high_pass`): subtract a blurred copy so only point-like
   detail remains, then subtract the frame's mean so frame-wide flicker cancels.
3. **Fold** (`Folder.add`): add each pixel's brightness into phase bins of the blink period, so noise
   averages out over many periods.
4. **Score** (`Folder.score`): correlate the folded profile with the beacon's waveform at every shift
   (the matched filter). This gives a z-score per pixel.
5. **Decoys**: score the same data against waveforms no beacon sends. A candidate is credible only if
   it beats the best decoy ("margin" > 0).

The waveforms ([beacon/codes.py](beacon/codes.py)) are the firmware's modes, by the same names:
`sq1`, `sq12`, `mseq63`, `manch31`, `gold`.

## Run

```powershell
cd detector
py -m venv .venv
.\.venv\Scripts\python -m pip install -e ".[test]"
.\.venv\Scripts\beacon-detect C:\path\to\clip.mp4 --mode sq1 --mode mseq63
.\.venv\Scripts\python -m pytest -q              # synthetic end-to-end tests, ~2 min
```

`beacon-detect` prints the top candidates per mode: pixel, score, margin over the best decoy and
first-on time. `--start`/`--duration` pick a window and `--out` writes JSON.
`python -m beacon.detect` does the same.

## Layout

```
beacon/       the library: video, register, fold, detect (data flow), codes, synth (test clips),
              optics + camera (shared models for the studies)
studies/      link_budget, power_budget, encoder_sweep, pnp_study, descent_study
              (run: python studies/<name>.py --help)
tests/        pytest: the detector finds a faint LED in synthetic swaying clips; code properties
```

**Status:** a faint 1 Hz LED was found at ~37 ft in daylight, plus 7 of 7 night clips, all on
real footage, with the previous pipeline (2026-11-18; see
[FINDINGS](../docs/findings/FINDINGS.md)). The current pipeline (2026-12-01) passes the
synthetic tests: a 6 DN LED, three times the noise, is found within 1 px. It hasn't been re-run
on the real clips yet. Everything about the OV9281 camera is still modelled.

**Data:** clips never go in git. Ask the team for them.
