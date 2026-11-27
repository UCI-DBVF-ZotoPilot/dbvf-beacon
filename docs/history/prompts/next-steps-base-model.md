# Prompt: from one detection to a tunable beacon detector, and IR vs visible

Paste everything below the line into a new Claude Code session opened in
`%USERPROFILE%\projects\dbvf_beacon_detect`.

---

You are continuing a research project that finds small blinking beacon LEDs
in video from a moving camera. The end use is a drone at about 30 ft (9 m)
looking straight down with an **Arducam B0332 (OmniVision OV9281)**. That
camera is 1 MP, monochrome, global shutter, has **no IR-cut filter**, sends
MJPEG at 100 FPS over USB, and has an M12 lens with a 70 degree HFOV
(fx about 914 px).

Read `README.md` and `FINDINGS.md` first. They are the ground truth for what
has been done and measured. Then do the work below in phases. Record each
phase's results as a dated entry in `FINDINGS.md` before moving on.

## Where things stand

- **Pipeline** (`pipeline/`):
  1. Register each frame to a reference frame: ORB + RANSAC homography, then
     a DIS dense-flow residual.
  2. Spatial high-pass.
  3. Per-pixel regression matched filter for a 50%-duty square wave, with an
     unknown phase and a frequency within +/-3%. Nuisance regressors cover
     slow drift and codec keyframes.
  4. Run the same search at decoy frequencies (0.71, 0.83, 1.21, 1.37 and
     1.53 Hz) to get an empirical false-alarm level.
  - GPU (PyTorch, CUDA) for steps 2-4, about 30-50 s per 7.5 s 720p clip.
- **One validated detection.** A red LED blinking at 1 Hz (ESP32 firmware in
  `../dbvf_mock_active_ir_beacon`) was found at reference point (562, 320) in
  a hand-swayed phone clip at about 37 ft. The clip is
  `%USERPROFILE%\Downloads\ProtoCam_20261118_160911_478_src1280x720_out1280x720_100fps.mp4`.
  The user confirmed it by eye.
- **The open problem.** In the whole-frame (blind) run, the true LED ranked
  #1 in the R channel only by *margin* (its own 1 Hz z minus its own decoy
  z). Its raw z (27.5) was **beaten by decoy-frequency z elsewhere** (up to
  about 36), and plain grass scores z about 8. So the z statistic is badly
  calibrated: the residuals are temporally correlated and heavy-tailed
  (registration error, wind-blown foliage, edges, codec artifacts). Inside a
  user-given search box the detection was clean; blind detection is not yet
  trustworthy.
- **Encoder sweep** (`experiments/encoder_sweep.py`). Synthetic LEDs were
  injected into the real clip and re-encoded.
  - At 8 Mbps only 6-25% of a 12 DN LED's brightness step survives;
    50 Mbps keeps about 75%.
  - Colour survives at about 1% under 4:2:0 compression.
  - All-intra is worse than a long GOP.
  - LEDs of 3-6 DN were not detected even without re-encoding, so the floor
    in this footage is set by registration and the original compression.
- **Link budget** (`experiments/link_budget.py`), daylight, nadir view,
  30 ft, mono OV9281. Contrast = LED pixel / ground pixel, 5 mm indicator:
  - Red 630 with no filter: 0.64 on grass.
  - **660 nm + bandpass:** 17.9 on grass, 2.8 on concrete.
  - 850 + bandpass: 2.5 / 3.7. 850 with no filter: 0.41 / 0.25.
  - **940 + bandpass:** 5.4 / 7.7.
  - Without a filter, 74% of a mono OV9281's grass signal is near-IR, since
    vegetation reflects about 48% in NIR against about 5% in red.
  - The spectra are coarse (+/-2x), and the visible QE is assumed.
- **ProtoCam** (Android app, `%USERPROFILE%\AndroidStudioProjects\ProtoCam`)
  is the phone recorder. Its lab build takes `encoder_*` launch extras for
  bitrate and GOP sweeps. The phone has an IR-cut filter, so it cannot test
  IR beacons.

## Environment

- Windows 11. Use PowerShell or Git Bash. Python 3.14 via `py`.
- RTX 5080 Laptop GPU, 16 GB. Set up a `.venv` in the repo per `README.md`;
  torch comes from the cu130 index.
- Analysis caches (decoded frames, flow, stabilized stacks) are multi-GB.
  Keep them outside the repo (for example `%TEMP%\beacon-work`) and
  regenerate them with the pipeline. Check free disk space first.
- Run Python that reads downloaded or untrusted files with `-I`.

## Constraints and working rules

- Don't fool yourself. The real red LED is the **only true field positive**
  we have. Never train, tune or pick thresholds on it. Keep it as a held-out
  test and report its rank and margin honestly, including when they get
  worse.
- Calibrate claims. Separate what was measured from what was modelled, and
  give numbers with their uncertainty.
- Don't buy anything, send anything, or touch the phone without asking.
  When a phone is involved, show every `adb` command to the user, never
  screenshot the phone, and never read personal files from it.
- Capability limits are objectives to work around, not reasons to stop. If
  something can't be done with current data, say what data or hardware
  would unblock it and park it as an open objective.
- Put code in `pipeline/` (detection), `experiments/` (one-off studies) and,
  new, `models/` (trained or tuned detectors and their configs). Keep the
  existing scripts working.

## Phase 1: diagnose the false positives in the blind run

1. Re-run the whole-frame detection on the clip. For the top 50 pixels by
   raw z at **any** frequency (target or decoy), record:
   - location;
   - category (foliage, high-contrast edge, sky boundary, frame-border
     region, textured grass, other);
   - which frequency won;
   - harmonic structure: the 3rd harmonic relative to the 1st (a square wave
     gives 1/3) and the even harmonics (a square wave gives about 0);
   - cycle-to-cycle phase consistency;
   - spatial extent.
2. Check how well z is calibrated. Pool decoy-frequency z over pixels and
   compare it with the null the matched filter assumes. Estimate each
   pixel's residual noise spectrum. How correlated in time is it, and how
   much does that inflate z?
3. List the features that separate the real LED from the top false hits.
   Use only *decoy-frequency* behaviour and synthetic injections to measure
   this, not the real LED.

## Phase 2: an evaluation harness with ground truth

1. Generalize `experiments/encoder_sweep.py` into a reusable injector. It
   should put LEDs with known amplitude, PSF, frequency, duty, phase,
   colour/spectrum and optional ID code into any registered clip, with the
   scene motion (homography + flow) applied.
2. Metrics:
   - probability of detection against amplitude (DN, and contrast C);
   - false alarms per megapixel-second at fixed thresholds;
   - ROC / precision-recall curves;
   - **rank of the true LED in a whole-frame search.**
3. Background bank: so far, the one grass/sidewalk/trees clip. Write down
   which backgrounds to record next and how: night indoor, concrete,
   asphalt, mixed; phone now, OV9281 later.

## Phase 3: a base detector to tune per background and LED

Build two detectors and compare them on the harness:

- **(a) Improved statistical detector.** Whiten each pixel's noise (or use
  generalized least squares with an estimated noise spectrum), fit robustly,
  and calibrate the score against decoys. Add a spatial compactness prior
  (a point-spread template, not a single pixel) and check the harmonic and
  cycle-consistency structure. The output should be a calibrated
  false-alarm probability, not a raw z.
- **(b) Learned detector.**
  - **Training data:** positives are injected LEDs over many amplitudes,
    phases, frequencies, PSFs and compression settings; negatives are random
    background patches, oversampled at the false-hit categories from
    Phase 1.
  - **Model:** small first, for example gradient boosting on the Phase 1
    features, or a compact CNN on stabilized spatio-temporal patches
    (about 33x33xT).
- **Parameterize by the LED, not by the scene.** Inputs are the camera's
  channels: RGB on the phone, a single luma channel on the OV9281. The
  LED's spectral signature becomes a per-channel weight vector:
  - red appears in R before compression and in luma after;
  - IR is luma only, on a mono sensor.

Design the base model so that tuning means a small, documented step: fine-
tune or re-weight on injections into the *target background's* footage,
with a target LED colour or spectrum. Write down what has to be recorded to
tune for a new site.

## Phase 4: tune for this case (red LED, grass, daylight, phone)

1. Tune the base model on injections into this clip only. Exclude a window
   around (562, 320) from all training and threshold-setting.
2. Then test on the real LED:
   - whole-frame rank;
   - margin over the best false hit;
   - the detection threshold needed;
   - how many seconds of video are needed for a reliable detection.
3. Success means the real LED is #1 in the whole frame with a clear margin
   at a stated false-alarm rate. If it isn't, report why and what data
   would fix it.

## Phase 5: decide IR or visible beacons for the OV9281, and justify it

Turn the link budget into a decision. Weigh each criterion explicitly and
show the working:

- Background reflectance across the terrain we'll fly over (vegetation is
  dark at 660 nm and bright in NIR; man-made surfaces are flatter), and the
  solar spectrum (water-vapour dip near 940 nm).
- OV9281 sensitivity at each wavelength (datasheet ratio 850:940 = 2:1;
  visible QE unknown), the M12 lens's IR focus shift, and whether bandpass
  filters are available and mountable (M12 or front-mount).
- **A bandpass filter blinds the camera to everything else.** Does the drone
  camera have other duties (navigation, mapping, people)? Consider a second
  camera, or a split filter.
- LED options: radiant intensity per watt at 660/850/940 nm, beam angle
  against the drone's lateral offset, and pulsed overdrive.
- Eye safety (IEC 62471; high-power IR is invisible, so there's no blink
  reflex) and whether people should or shouldn't see the beacon.
- Sun glints and specular flicker (false positives), MJPEG compression on
  the mono stream, weather and haze, cost.
- The blink waveform. A faster rate than 1 Hz (for example 8-15 Hz, not a
  multiple of the keyframe rate) to escape low-frequency motion noise;
  optional per-beacon ID codes; precise timing (an ESP32 hardware timer,
  not `vTaskDelay` with logging).

Deliverables:

- A decision matrix and a recommendation, with conditions such as "if the
  terrain is mostly vegetation, then ..." and the uncertainty.
- The **cheapest physical experiment that would settle it**. For example:
  660, 850 and 940 nm LEDs and matching 50 nm bandpass filters on the
  OV9281, recorded over grass and concrete at a measured distance in
  daylight; measure contrast, then run the detector.
- A parts list (ask before buying anything).

## Report back

End with a short summary:

1. What was measured, and what was modelled.
2. The real LED's whole-frame rank, before and after.
3. The IR or visible recommendation and its conditions.
4. The next physical tests.
5. Open objectives, each with a way around it.
