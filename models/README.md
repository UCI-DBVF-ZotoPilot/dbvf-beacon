# models/: beacon detectors and how to tune them

Two detectors share one interface (`det(stack, vfrac, tt) -> {"score": (G,H,W), ...}`,
group 0 = target frequency, groups 1.. = decoy frequencies), so the harness
(`experiments/run_harness.py`) and the real-LED test can score either.

| Name | File | What it is |
| --- | --- | --- |
| `ols_z`, `ols_margin` | `baseline.py` | the original `gpu_detect.py` statistic (reference only) |
| `gls`, `gls-shape` (+ ablations `-nomotion`, `-nopsf`, `-nowhite`) | `stat_detector.py` | detector (a): whitened (GLS) square-wave matched filter, motion regressors, PSF template, square-wave shape test, decoy-calibrated FA rate |
| `learned-*` | `learned.py`, `train_learned.py`, `trained/` | detector (b): gradient boosting on per-candidate features, candidates from `gls-shape` |

## Parameterized by the LED, not the scene

- **Channel weights `w`** (BGR order): the LED's signature in the camera's channels
  *as it survives the codec*. Phone + red LED: luma weights `core.W_LUMA`, because
  4:2:0 compression removes the colour (encoder sweep: 1% of the red chroma survives).
  Before compression or with 4:4:4: `core.W_R`. OV9281 (mono): all channels are the
  same, so any normalized `w` works; use luma.
- **Waveform**: blink frequency (`hz`, searched +/-3%), duty (templates assume 50%),
  decoy frequencies (must avoid the target's harmonics and the codec's keyframe rate).
- The learned model's features are frequency-relative and channel-agnostic, so the
  same trained model is reused for another colour or blink rate. Only the candidate
  stage and the injections change.

## Tuning for a new site (or camera, or LED)

What to record at the site (per background type, see FINDINGS.md "Background bank"):

1. **>= 60 s with no beacon in view**, flown or swayed like the real mission, with the
   real camera and its real encoder settings (OV9281: MJPEG quality and fixed
   exposure as flown). This is the negative set and sets the FA calibration
   (60 s at ~0.7 Mpx resolves ~0.02 FA/Mpx.s).
2. **One take with the real beacon** at a measured distance and offset. This
   confirms the post-codec amplitude and contrast that the injections should cover,
   and is the held-out test. It is never used for training.
3. Notes: height, sun, wind, exposure, encoder settings.

Steps (about 30 min of GPU time per minute of footage):

```powershell
$py = ".\.venv\Scripts\python"; $W = "$env:TEMP\beacon-work-site"
& $py -I pipeline\decode.py site_background.mp4 $W
& $py -I pipeline\register.py $W
& $py -I pipeline\flow_cache.py $W
& $py -I experiments\diagnose_fp.py $W              # caches the stack, categories, calibration
# inject LEDs with the target colour / waveform / codec, build datasets, refit:
& $py -I models\train_learned.py $W --name learned-site --configs all
& $py -I experiments\run_harness.py $W --det gls-shape,learned-site --mode raw+mjpeg-q3
```

- Set the injection amplitudes (in `train_learned.CONFIGS`) to bracket the amplitude
  measured in recording 2, and the encoder to the camera's (`inject.ENCODERS`; add the
  real MJPEG quality).
- For a different LED colour, change `color` in the configs (`inject.COLORS`) and `w`.
- Retraining from scratch takes minutes (gradient boosting on ~50k candidates). To
  keep the base model's knowledge, concatenate the base datasets
  (`WORK/learned/ds_*.npz`) with the new site's, weighting the new site higher.
- Thresholds: take them from the new site's *decoy* candidates (`fa_rate` output) and
  check them against the site's target-frequency background in the harness. They
  only transfer if the harness's decoy FA matches its target FA (see FINDINGS.md:
  at 1 Hz with a 1 s keyframe interval they don't).
- Never train or set thresholds on the take with the real beacon; exclude its window
  (`--avoid`/`REAL_LED` in `pipeline/harness.py`).
