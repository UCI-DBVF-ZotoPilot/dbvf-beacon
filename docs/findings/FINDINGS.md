# Findings

Dated lab log, newest at the bottom. Each entry separates what was measured from what was
modelled. Paths and script names are as they were on the day. Since 2026-12-01:
- the detector is the `detector/beacon` package; the old `pipeline/`, `models/` and
  `experiments/` scripts named below are in git history (the five cited studies moved to
  `detector/studies/`);
- the firmware (called `../dbvf_mock_active_ir_beacon` in older entries) is in
  `device/firmware/esp32_beacon/`;
- the beacon template, PCB and BOM documents are in `device/hardware/`.

## 2026-11-18: first detection, red LED, swayed phone, daylight

**Setup**
- Clip: `ProtoCam_20261118_160911_478_src1280x720_out1280x720_100fps.mp4`,
  from the ProtoCam lab GPU path, camera 2, 1280x720 at 100 FPS, at the
  native 72.5 degree HFOV (f = 873 px, no emulation profile).
- Scene: outdoors in daylight, with the phone deliberately swayed by hand.
- Beacon: a red LED on a breadboard on a closed, upside-down 18" laptop,
  driven by `dbvf_mock_active_ir_beacon` (1 Hz, 50% duty). It was too small
  to see in single frames.

**Frame timing is genuine.** The container PTS is the sensor timestamp
(`SurfaceTexture.timestamp` -> `eglPresentationTimeANDROID`).

- 747 frames over 7.4601 s = 99.998 FPS.
- 739 of 746 intervals are exactly 10.000 ms; the rest are 9.9 or 10.1 ms.
- No gaps, no duplicate frames.

**The LED was found** at reference point (562, 320), just above the
breadboard. The user confirmed it against a still photo.

- **Size:** a 2x2 px core at 11-13.5 DN with a 3-5 DN halo, about 6-8 px in
  all, 18x the local noise.
- **Colour:** it appears **gray**, with an equal ~6 DN step in B, G and R and
  red-minus-green/blue chroma near 0. The 2026-11-18 encoder sweep confirms
  why: chroma is lost.
- **Consistency:** +4.5 to +7.8 DN in every full cycle.
- **Rate:** 0.990 Hz, first ON at 0.76 s. That fits the firmware: each
  `vTaskDelay(500)` half-period also carries an `ESP_LOGI` UART write, which
  stretches the period slightly past 1 s. (With 7.5 s of data, 0.99 cannot be
  strictly told apart from 1.00 Hz.)
- **Blind run:** without a search box it ranked #1 in R over the whole frame
  by margin over the decoy frequencies. Its raw z did not beat the highest
  decoy elsewhere in the frame, so blind detection at these encoder settings
  is not reliable.
- **Keyframe check:** global sharpness pulses 2.1% with the keyframes, and
  the correlation with the candidate is -0.35, so the candidate is not a
  keyframe artifact.

**Distance (estimated from the laptop's size).**

- The laptop is 30.9 px long, with its long axis square to the line of
  sight. An 18" laptop is 39.9-41.0 cm wide.
- d = 873 x 0.40 / 30.9 = **11.3 m (about 37 ft), range 35-39 ft**. Any yaw of
  the laptop makes it look shorter, so this leans high.
- The view was nearly horizontal, so the upward-facing LED was seen far off
  its axis. A nadir drone view sees it on-axis and should be considerably
  brighter.

**Confounds found in the recorder** (ProtoCam `VideoRecorder`):

- `KEY_I_FRAME_INTERVAL = 1` puts a keyframe every 100 frames, the same rate
  as the beacon.
- The bitrate is clamped to 8 Mbps, about 10 KB per frame; the keyframes take
  about 112 KB and P-frames 3-9 KB.
- Without regressing the keyframes out, they produced spurious 1-5 Hz hits.

## 2026-11-18: offline encoder sweep (experiments/encoder_sweep.py)

**Method**
- Synthetic LEDs were injected into the decoded daytime clip at 12 grass
  sites: a 2x2 px blob, 1 Hz, 50% duty, random phase.
- Amplitudes were 3, 6 and 12 DN, in two forms: gray (+A in B, G and R) and
  red (+3A in R only), two sites each.
- Each injected LED is placed through the clip's homography + flow, so it
  sways like a real object.
- The clip was re-encoded, decoded, and each LED measured with the regression
  matched filter.
- "Kept" is the fraction of the injected ON/OFF step that survives at the
  LED. "Detected" means z above the pooled local null p99.9.

**Caveats**
- The PC encoders are proxies for the phone's Qualcomm encoder.
- The base clip was already compressed once (at 8 Mbps).
- With only 2 sites per cell, single numbers are noisy; read the trends.

**Results** for the 12 DN LED (gray luma kept / red chroma kept / gray detected):

| Setting | Actual Mbps | Gray luma kept | Red chroma kept | Gray detected |
| --- | --- | --- | --- | --- |
| none (inject only, best case) | - | 80% | 83% | 2/2 |
| x264 baseline 8M gop100 (phone-like) | 8.4 | 23% | 1% | 1/2 |
| NVENC H.264 8M gop100 (HW, phone-like) | 8.1 | 6% | 1% | 0/2 |
| NVENC HEVC 8M gop100 | 8.3 | 10% | 1% | 0/2 |
| x264 baseline 8M gop37 | 8.4 | 25% | 1% | 1/2 |
| x264 baseline 20M gop100 | 21.0 | 61% | 12% | 2/2 |
| NVENC H.264 20M gop100 | 19.8 | 52% | 2% | 2/2 |
| NVENC HEVC 20M gop37 | 20.8 | 42% | 5% | 2/2 |
| x264 baseline 50M gop100 | 51.6 | 75% | 31% | 2/2 |
| NVENC H.264 high 50M gop37 | 49.2 | 70% | 29% | 2/2 |
| x264 baseline 50M **all-intra** | 50.8 | 12% | 1% | 2/2 (weak) |
| x264 **4:4:4** 50M gop37 | 52.6 | 73% | 67% | 2/2 |

Conclusions:

1. **Bitrate is the main lever.** At 8 Mbps every encoder loses most of a
   faint LED. 20 Mbps recovers about half, and 50 Mbps gets close to the
   best case.
2. **Colour is gone at 4:2:0.** Red chroma kept is 0-2% at 8-20 Mbps and
   about 30% even at 50 Mbps. Only 4:4:4 keeps it, and phone encoders don't
   offer that. **Detect on luma, not colour.** A mono sensor (OV9281) makes
   this moot.
3. **Don't use all-intra.** At 50 Mbps it kept only 12%, worse than 8M with
   a long GOP. A non-integer GOP (gop37) neither helps nor hurts the signal
   at the same bitrate; its value is breaking the beacon-rate coincidence.
   The cleaner way to do that is a keyframe only at the start (`gop -1`), or
   a beacon frequency that isn't a multiple of 1 Hz.
4. **HEVC was not better than H.264** at equal bitrate here.
5. **Floor in this footage:** 3 and 6 DN LEDs were not reliably detected even
   with no re-encode. The noise floor is set by registration error and the
   original phone compression, not the matched filter.
6. **Implication for the real LED:** it measured about 13 DN after the
   phone's 8 Mbps encode, which keeps roughly 6-25% of the signal. Before
   encoding it was probably several tens of DN.

Phone recommendation, to confirm on the device with the ProtoCam lab
`encoder_*` extras: **50 Mbps or more** (up to the encoder's maximum), a
**long GOP** (`encoder_gop_frames -1`), and AVC High or Baseline.

## 2026-11-18: daylight link budget, IR vs visible (experiments/link_budget.py)

**Setup:** nadir view from 30 ft, with a 70 degree, 1280 px camera, which
gives a 1.0 cm pixel footprint. The LED is on-axis, with 40% of its image in
the brightest pixel. The sensor is a mono OV9281 with no IR-cut filter; its
visible QE is assumed, and its 850/940 ratio comes from the datasheet. The
spectra are coarse, so read the ratios to about +/-2x.

Contrast is LED pixel / ground pixel, for a 5 mm indicator LED at 5 mW/sr:

| Configuration | Grass | Concrete | Asphalt | Soil |
| --- | --- | --- | --- | --- |
| red 630, no filter | 0.64 | 0.39 | 1.44 | 0.68 |
| red 660, 660/50 bandpass | 17.9 | 2.8 | 10.6 | 4.8 |
| IR 850, no filter | 0.41 | 0.25 | 0.93 | 0.44 |
| IR 850, 850/50 bandpass | 2.5 | 3.7 | 13.2 | 5.1 |
| IR 940, 940/50 bandpass | 5.4 | 7.7 | 26.7 | 10.1 |

A 1 W emitter at 200 mW/sr is 40x higher in every cell; with a bandpass
filter it saturates.

Conclusions:

1. **A bandpass filter matters more than the LED's wavelength.** With no
   filter, 74% of a mono OV9281's grass signal is NIR above 700 nm, because
   vegetation reflects about 48% in NIR against about 5% in red. Unfiltered
   IR is the worst option over grass.
2. **Over vegetation, deep red (660 nm) plus a red bandpass wins.** Grass
   absorbs at 660 nm (chlorophyll) and is bright at 850 nm.
3. **Over man-made or bare ground, 940 nm plus a bandpass wins.** The
   atmosphere's water-vapour band dims sunlight around 940 nm. 850 nm sits in
   between.
4. **Even an indicator LED, top-down and on-axis, should be strongly
   detectable at 30 ft with a filter.** The practical limits move elsewhere:
   the LED's beam angle against the drone's offset, saturation, sun glints
   (bright, broadband, and they flicker with motion, so the temporal code is
   what rejects them), and the codec.
5. **Rough cross-check against the field clip:** red 630, no filter, on
   grass gives C = 0.64 on-axis at 9.1 m. Correct for the phone's IR-cut
   filter (background about 0.26x), the LED being seen about 80 degrees off
   its axis (about 0.07x), and 11.3 m instead of 9.1 m (0.65x), and the
   prediction is about 0.1. The measured contrast was about 0.13 after
   compression. Same order of magnitude.

Why the OV9281 helps beyond IR sensitivity:

- **Mono.** There's no Bayer pattern and no chroma subsampling to lose the
  signal.
- **Global shutter.** No rolling-shutter shear from drone motion, and short
  exposures limit blur.
- **MJPEG is intra-only.** There's no GOP and no keyframe pulse. It is still
  lossy, so the camera's quality setting matters, and above 10 FPS the board
  only outputs MJPEG.

## 2026-11-18: Phase 1, why the blind run's false hits beat the LED (experiments/diagnose_fp.py, experiments/separating_features.py)

**Method.** The OLS matched filter of `gpu_detect.py` was re-run (shared code now in
`pipeline/core.py`; identical numbers: LED z 27.46 in R, decoy max 35.98). The top 50
local maxima (NMS radius 10 px) of raw z at *any* frequency in R were profiled. The
calibration of z was checked against a white-noise simulation of the identical
statistic (same design, same 2100 templates, 200 k simulated pixels). Separating
features were then measured on **synthetic** LEDs only (314 injected, 3-40 DN, gray,
0.98-1.02 Hz, random phase and PSF, fast path) against the 400 strongest decoy-
frequency and 400 strongest target-frequency maxima of the clean clip, with a 60 px
window around the real LED excluded. The real LED was not used for any of this.

**1. What the top 50 false hits are.**

- **All 50 won at the lowest decoy, 0.71 Hz** (fitted 0.689-0.717 Hz). None at 1 Hz.
  Their own 1 Hz z is only 1.9-7.2 (median 3.8).
- **All 50 are on the tree side of the frame:** 32 foliage (mostly branches and small
  trunks against darker leaves), 16 high-contrast edges (trunks, the building's roof
  line), 1 mulch, 1 frame border. Zero on grass. (Categories: rule-based masks drawn
  from the stabilized mean image, checked by eye on a crop montage.)
- **They are real, coherent oscillations, not random noise.** Phase coherence across
  cycles 0.95-0.999 (median 0.986); every full cycle had the same sign (100%). The
  hand sway has a spectral peak at 0.67 Hz (register.py: 0.27, 0.40, 0.54, 0.67 Hz),
  i.e. the decoy at 0.71 Hz sits on a sway harmonic. Local misregistration (Lucas-
  Kanade shift of the 41x41 patch around the hit, centre excluded; RMS 0.07-0.59 px,
  median 0.18 px) explains median 37% (IQR 21-48%) of the residual variance; camera
  position + velocity regressors explain 19%.
- **Harmonic structure is sinusoid-like, not square:** |A3|/|A1| median 0.10 (IQR
  0.08-0.17; square wave 0.33), even harmonics (|A2|+|A4|)/|A1| median 0.18 (square
  ~0). ON-OFF step 9-53 DN (median 23 DN, i.e. larger than the real LED's 12 DN).
- **Spatial extent:** half-max area 3-120 px (median 11; the LED-like core is 4-6),
  compactness (peak over the 6-15 px annulus) median 5.5.

**2. Calibration of z: badly inflated, mainly by temporal correlation.**

| Quantile of decoy z (max over 350 templates per group) | 50% | 99% | 99.9% | 99.99% | max |
| --- | --- | --- | --- | --- | --- |
| White-noise null (simulated, same statistic) | 2.08 | 3.71 | 4.34 | 4.86 | 5.7 (of 1e6) |
| Real clip, decoy groups, all valid pixels | 5.86 | 15.2 | 22.0 | 27.9 | 36.0 |

- One fixed template (1.21 Hz, phase 0) across pixels: std **3.35** (should be 1.0),
  robust (MAD) std 3.23, kurtosis 3.2. So across pixels the statistic is roughly
  Gaussian but **3.3x too wide**: the problem is scale (coloured noise), not mainly
  heavy tails. 23% of pixels have |z| > 4 on a single template (Gaussian: 6e-5).
- Residuals (after the drift and keyframe regressors) have lag-1 autocorrelation
  0.75-0.82 (median per category; frame border 0.45) and per-pixel kurtosis 3.4-3.8
  (6.6 at the frame border). The spectrum is red.
- Predicted inflation of z^2 for a square wave from the measured spectra (template-
  weighted PSD at f, 3f, 5f, 7f over the broadband mean): **about 12 at 1 Hz** (z
  inflated ~3.4x) on grass, foliage and edges alike, but **20-26 at 0.71 Hz** (z
  ~4.5-5x). This frequency dependence is why the 0.71 Hz decoy dominates the raw-z
  ranking, and it means a single decoy-pooled threshold over-states the false-alarm
  rate at 1 Hz while under-stating it at 0.71 Hz.

**3. Features that separate an LED from the false hits** (AUC, injected LEDs vs hits,
raw z matched to 15-40; full tables in `WORK/diag/sep_auc_luma.json`):

| Feature | vs decoy hits | vs 1 Hz hits | Direction |
| --- | --- | --- | --- |
| square-wave share of the harmonic-model power | 0.91 | 0.94 | LED 0.97, hits 0.80-0.82 |
| spatial compactness | 0.88 | 0.92 | LED 9.6, hits 4.3-4.7 |
| 3rd-harmonic SNR | 0.81 | 0.91 | LED higher |
| \|A3\|/\|A1\| | 0.88 | 0.83 | LED 0.30, hits 0.15-0.16 |
| ON-OFF map peak offset from candidate | 0.78 | 0.78 | LED 0 px, hits ~10 px |
| camera-motion R^2 | 0.90 | 0.63 | LED 0.03, hits 0.04-0.14 |
| local-shift R^2 | 0.80 | n/a | LED 0.02, hits 0.13 |
| spectral peakiness (line/local floor) | 0.86 | | hits *higher* |
| phase coherence | 0.92 | 0.80 at z 8-20 | hits *higher* |

- **Cycle-to-cycle consistency does not favour the LED.** The false hits are genuinely
  periodic (sway), so they are *more* coherent than a moderately strong LED. Do not use
  "consistent every cycle" as LED evidence; use the waveform *shape* instead.
- Per-category frequency-dependent noise + motion-locked oscillations explain the
  problem. Fixes, in order: (i) whiten per pixel / per frequency so decoys and target
  are exchangeable; (ii) regress out local misregistration and camera motion;
  (iii) score shape (square-wave harmonics) and compactness, not just the fundamental.

Caveats: one clip; feature AUCs come from injected LEDs on the fast path (no codec
loss), so the harmonic features will be weaker for compressed or faint LEDs.

## 2026-11-18: Phase 2, injector and evaluation harness (pipeline/inject.py, pipeline/harness.py, experiments/harness_check.py, experiments/run_harness.py)

**Injector** (`pipeline/inject.py`, generalizes `encoder_sweep.py`). An `LED` has a
reference-frame position, amplitude (ON-OFF step of the core pixel, DN), Gaussian PSF
sigma, waveform (square wave: frequency, duty, phase; or a binary ID code at a chip
rate) and a BGR weight vector for its colour as the sensor sees it before compression
(`gray`, `red_phone` = (0.05, 0.15, 1.0), `red_only`, `mono`). Two paths:

- *raw*: drawn into each raw frame where the scene point lands (homography + cached
  flow, optional measured residual misregistration), rounded to 8 bit, optionally
  re-encoded in memory (`x264`/`NVENC` phone proxies, `MJPEG` fixed-q for the
  OV9281), then re-stabilized (`core.stabilize`).
- *fast*: added straight into the stabilized high-passed stack (no warp, codec or
  rounding). Thousands of LEDs per minute.

**Fidelity check** (120 gray LEDs, 1 Hz, same sites through each path; fraction of the
injected step recovered at the LED, luma, median [IQR]; OLS z median):

| Path | 6 DN | 12 DN | 24 DN |
| --- | --- | --- | --- |
| fast | 0.86 [0.73, 0.94], z 14.8 | 0.82 [0.78, 0.85], z 28.9 | 0.80 [0.74, 0.83], z 42.1 |
| raw | 0.77 [0.65, 0.88], z 13.5 | 0.75 [0.70, 0.84], z 27.1 | 0.73 [0.67, 0.79], z 36.0 |
| raw + measured jitter | 0.76, z 13.6 | 0.73, z 25.4 | 0.72, z 33.8 |
| raw + x264 baseline 8M gop100 (8.4 Mbps) | 0.28 [0.19, 0.43], z 5.5 | 0.24 [0.13, 0.36], z 7.7 | 0.35 [0.26, 0.42], z 15.0 |
| raw + x264 baseline 50M gop100 (51.5 Mbps) | 0.69, z 12.4 | 0.71, z 25.5 | 0.70, z 35.2 |
| raw + MJPEG q3, 4:2:0 colour (164 Mbps) | 0.61, z 11.2 | 0.62, z 22.2 | 0.62, z 30.9 |

- The fast path is **~1.1x optimistic** against the raw path (warp interpolation and
  rounding). Its amplitude axis should be read as "amplitude after the codec".
- Measured residual misregistration at random sites is 0.12 px RMS (median) and costs
  only 2-6% of z. Registration error matters for the *background*, not the LED.
- 8 Mbps keeps 24-35%, matching the earlier sweep (23%). MJPEG q3 keeps ~60%. The real
  OV9281's MJPEG quality setting is unknown and must be measured.

**Metrics** (`harness.evaluate`): LED score = max within 2 px; background = local
maxima (NMS 10 px) of the target map outside 15 px of every injected LED and 60 px of
the real LED; FA rate = count / (valid Mpx x s); Pd vs amplitude and vs contrast C =
amp / local background DN; ROC and PR; whole-frame rank = 1 + background maxima above
the LED; the decoy maps give an independent background for checking calibration; Pd
is also broken down by scene category.

**Resolution limit.** One 7.5 s clip gives ~3.8 Mpx.s of background after exclusions,
so the lowest resolvable FA rate is ~0.27/Mpx.s. "FA 0" below means "above the highest
background maximum in the clip". Lower rates need more footage (see the bank below).

**Baseline results** (OLS z as in `gpu_detect.py`, luma, 300 LEDs at 0.985-1.015 Hz):

| Injection | Amplitude for Pd >= 0.5 at FA 0.5/Mpx.s | Pd at 24 / 32 DN, FA 0 | Notes |
| --- | --- | --- | --- |
| fast (= post-codec amplitude) | ~12 DN (Pd 0.64) | 0.85 / 0.85 | strong LEDs missed only in foliage / border |
| raw + x264 8M (pre-codec amplitude) | ~24 DN (Pd 0.61) | 0.52 / 0.70; 48 DN: 0.91 | grass 0.74, foliage 0.49, border 0.41 (amp >= 12) |

- `ols_margin` performs the same as `ols_z` at the target frequency (within +/-0.05).
- Calibration: at the target-map thresholds, the decoy maps of OLS z give 15-50x
  *more* false alarms (Phase 1: frequency-dependent inflation). A decoy-calibrated
  OLS threshold would be far too conservative at 1 Hz.
- Every strong LED (>= 16 DN post-codec) that was missed sat in foliage, at the sky
  edge or the frame border, where wind-driven variance gives a 32 DN LED only z ~6.
  This is a physical limit of the background, not a bug.

**Background bank: what to record next** (each >= 60 s, so FA rates down to
~0.005/Mpx.s become measurable; the drone at 9 m nadir if possible, otherwise a pole
or a high window, with the camera swayed by hand to mimic drone motion):

| # | Background | Why | Phone now | OV9281 later |
| --- | --- | --- | --- | --- |
| 1 | Short grass, full sun, light wind | the main case; this clip's right half | ProtoCam lab, 50 Mbps, `gop -1` | MJPEG max quality, fixed exposure |
| 2 | Trees / shrubs from above, windy | dominant false hits (Phase 1) | same | same, with and without bandpass |
| 3 | Concrete / pavement, sun | flat NIR, specular glints | same | same |
| 4 | Asphalt + road markings, cars | bright edges, moving objects | same | same |
| 5 | Mixed (grass, path, parked car, people walking) | realistic clutter | same | same |
| 6 | Water or wet surfaces | sun glint flicker | same | same |
| 7 | Night / dusk, street lights, indoor LED lighting | mains flicker at 100/120 Hz aliases, other blinking lights | same | same, IR LEDs |

Record one take per background **without** a beacon (pure background for FA rates and
negatives) and one with the beacon at a measured position and distance (for the
codec and contrast check). Note: date, time, sun elevation, cloud, wind, height,
encoder settings, exposure. The phone has an IR-cut filter, so IR beacons need the
OV9281.

## 2026-11-18: Phase 3, two base detectors (models/stat_detector.py, models/learned.py)

**(a) Statistical detector `gls` / `gls-shape`** (details in the module docstring):
point-spread spatial template (Gaussian sigma 1 px); shared nuisance basis plus camera
position + velocity; per-pixel regression on the local (32 px tile) Lucas-Kanade
misregistration; per-pixel spectral whitening (3x3-spatial mean periodogram, running
median over +/-0.4 Hz, which ignores narrow lines so an LED cannot whiten itself away);
GLS square-wave matched filter (0.6-25 Hz); optional square-wave shape test at each
pixel's best template (z = r1 z1 + rh zh; d = rh z1 - r1 zh ~ N(0,1) for a square wave;
score = z - 2 relu(d - 2)); decoy-calibrated FA rate per Mpx.s and per-frame Pfa.

- *Look-elsewhere trap found and fixed:* maximizing a shape-penalized score over 350
  templates did nothing (noise in the harmonic estimate always finds a template that
  passes). The shape test must be evaluated only at the best square-wave template.

**Harness, fast path (post-codec amplitude), 300 LEDs, luma** (Pd at a threshold
above every target-frequency background maximum of the clip, i.e. FA < ~0.27/Mpx.s):

| Detector | 6 DN | 8 DN | 12 DN | 16 DN | 24 DN | 32 DN | k=0 threshold | decoy FA at that threshold |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| ols_z | 0.24 | 0.33 | 0.64 | 0.79 | 0.85 | 0.85 | z 22.6 | 15/Mpx.s (15-50x off) |
| gls | 0.12 | 0.24 | 0.58 | 0.73 | 0.88 | 0.85 | 11.4 | 0.05/Mpx.s |
| gls-shape | 0.21 | 0.42 | 0.64 | 0.76 | 0.88 | 0.91 | 10.0 | 0.21/Mpx.s |
| gls-nopsf-shape | 0.21 | 0.42 | 0.70 | 0.79 | 0.88 | 0.91 | 10.3 | 0.16/Mpx.s |

- Raw path + x264 8 Mbps (pre-codec amplitude): all four detectors within +/-0.05 of
  each other (Pd@FA 0.5: 24 DN 0.58-0.61, 32 DN 0.70-0.73, 48 DN 0.91-0.94).
- **What whitening buys is calibration, not ranking at 1 Hz.** Decoy-derived thresholds
  now land within ~1-4x of the target background (OLS: 15-50x). The remaining offset
  goes the *other* way: the 1 Hz target map has more false hits than the decoy maps,
  consistent with codec keyframes at exactly 1 Hz leaking into the target band.
  Decoy-calibrated FA rates at 1 Hz on this phone are therefore optimistic by ~2-4x.
- Ablations: motion regressors and the PSF template change Pd by <= 0.1 either way;
  no single component dominates.
- Remaining top false hits: wind-blown foliage with sinusoidal waveforms near 1 Hz
  (|A3|/|A1| 0.01-0.26), several at the +3% frequency-grid edge.

**(b) Learned detector `learned-base`**: candidates = `gls-shape` local maxima (2500
target + 600 per decoy, NMS 5 px); 24 frequency-relative features (Phase 1 list + GLS
score, best other-group GLS score, margin; raw OLS z dropped); sklearn
HistGradientBoosting (300 iterations, lr 0.06, 31 leaves); scores calibrated by decoy
candidates. Trained on 4 fast-path injection sets (seeds 101-104, 2-48 DN, gray,
0.985-1.015 Hz, PSF sigma 0.6-1.2): 15,965 candidates, 1,057 positives; real-LED
window (r = 60 px) excluded from all training.

- Spatial 2-fold CV (128 px checkerboard): AUC 0.966. Pd at a threshold above every
  held-out target-frequency background candidate (~FA 0.5/Mpx.s): 12 DN 0.72-0.90,
  16 DN 0.90-1.00, 24 DN 0.94-0.97 (`gls-shape` on the harness: 0.64 / 0.76 / 0.88).
  Pd 0.35-0.65 at 2-6 DN is suspiciously high and suggests the model also learns
  fast-path specifics (see Phase 4).
- The codec-matched training sets (x264 / NVENC / MJPEG raw path) are defined in
  `models/train_learned.py` but were **not** built: see the operational note below.

**Parameterization and tuning** are documented in `models/README.md`: channel
weights `w` (phone red LED after 4:2:0 -> luma; OV9281 -> its single channel),
blink frequency/decoys, frequency-relative features; tuning = record >= 60 s of beacon-
free background at the site with the real camera + one held-out beacon take, inject
the target LED through the real codec, refit, recalibrate on decoys.

**Operational note (crashes).** Two system crashes (bugcheck 0x20001 at 18:39, a
hard reset at ~18:50) and one near-crash happened during training. Cause found:
`core.channel_mix` built a float32 copy of the whole stack (8.3 GB) on the 16 GB GPU;
on Windows the driver then spilled GPU memory into system RAM (commit reached
66 GB of 69 GB). Fixed: chunked `channel_mix`, a per-process GPU memory cap
(`BEACON_GPU_FRAC`, default 0.7, giving a clean OOM instead of a spill), optional GPU
idle per chunk (`BEACON_THROTTLE`), CPU threads capped at 4. With the fixes, training
peaked at 11.2 GB GPU and never went below 16.7 GB free RAM.

## 2026-11-18: Phase 4, tuned for this clip, tested on the real LED (experiments/real_led_test.py, experiments/real_led_diagnose.py)

All training and threshold-setting excluded a 60 px window around (562, 320). The real
LED was scored once per detector after the models were frozen. (One rerun: the first
`learned-base` test excluded the LED window at inference too, a bug that made the LED
unscorable; fixed so the window applies only to training and decoy calibration.)

**Whole-frame result, 7.46 s, luma** (rank among ~1,500 background local maxima,
NMS 10 px, everything except a 12 px disc around the LED):

| Detector | LED score | Rank | Best background | Margin | Calibrated FA at the LED's score |
| --- | --- | --- | --- | --- | --- |
| **ols_z (before)** | 27.6 | **1** | 22.6 (foliage) | **+5.0** | none (decoy calibration 15-50x off) |
| ols_margin | 23.0 | 1 | 19.8 | +3.3 | none |
| gls | 10.2 | 2 | 11.4 (foliage) | -1.3 | 0.13/Mpx.s (Pfa per frame 0.51) |
| gls-shape | 8.2 | 56 | 10.0 | -1.8 | 3.4/Mpx.s |
| learned-base | 1.14 | 5 | 2.67 (grass) | -1.5 | 0.056/Mpx.s (Pfa per frame 0.26) |

R channel: ols_z rank 1 (+4.9), gls rank 2 (-0.85), gls-shape rank 91.

- **"Before" needs restating.** The earlier blind run ranked candidates by z at any
  frequency, where 0.71 Hz decoy hits won (Phase 1). At the target frequency alone the
  LED was already #1 by raw OLS z, by +5.0, against a threshold set from this clip's
  own target-frequency background (LED window excluded; FA < ~0.27/Mpx.s, the
  resolution limit of one clip). That threshold does not transfer: OLS has no working
  calibration.
- **The tuned detectors did not meet the success criterion.** Calibrated (GLS) and
  learned scores rank the real LED 2nd and 5th, with the best false hit 1.3-1.5 units
  above it. A threshold at the LED's score corresponds to 0.06-0.13 false alarms per
  Mpx.s, i.e. a 26-51% chance of a false alarm in a 7.5 s frame.

**Why** (diagnostic, not used for tuning; percentiles against the training data):

- The real LED's waveform is **nearly sinusoidal**: |A3|/|A1| = 0.08 (square 0.33; 1st
  percentile of injected LEDs), 3rd-harmonic SNR 1.4 (2nd percentile), square-wave
  share of harmonic power 0.86 (10th percentile). `gls-shape` therefore penalized it
  by 1.9, and the learned model, which leans on shape, scored it low.
- Most likely cause: the phone's 8 Mbps P-frame encoder renders each ON/OFF step
  gradually over several frames (rate control spreads the residual), which low-passes
  the edges. The keyframe interval (1 s) is also locked to the 1 Hz blink. The fast-path
  injections skip the codec, so the training data taught "LEDs have sharp edges".
  The codec-matched raw-path datasets would have covered this; they were skipped
  for the crash safety reasons above.
- Otherwise the real LED looks like an injected one: compact (compactness 24, top 2%;
  half-max area 4 px), no motion or misregistration correlation (R^2 0.02 / 0.006),
  high spectral peakiness. It sits next to a high-contrast edge (local gradient top 2%).

**How many seconds** (real LED, rank among background maxima, first / last N s):

| Window | ols_z | gls |
| --- | --- | --- |
| 2 s | 308 / 1377 | 1223 / 1472 |
| 3 s | 22 / 181 | 1337 / 439 |
| 4 s | 1 (+0.6) / 34 | 667 / 269 |
| 5 s | 1 (+2.2) / 5 | 41 / 166 |
| 6 s | 1 (+4.9) / 4 | 7 / 24 |
| 7.46 s | 1 (+5.0) | 2 |

At 1 Hz on this phone codec, a reliable detection needs **more than 6 s (>= ~7
cycles)**; 6 s still fails for one of the two windows. Phase 5 point 2 (measured noise
spectrum) suggests a 12.5 Hz blink would need roughly 1/20 of the time for the same
SNR, if the codec keeps the step.

**What data would fix it**, cheapest first:

1. Codec-matched training: build the raw-path x264/NVENC 8 Mbps injection sets that
   `train_learned.py` already defines (CPU-heavy encode: run alone, threads capped,
   with the memory fixes), so positives carry the codec's smoothed waveform. Then
   retest. Expect the shape prior to stop hurting.
2. A phone take at **50 Mbps, `encoder_gop_frames -1`**, same scene and beacon: the
   step should survive with sharper edges (encoder sweep: 75% kept).
3. Beacon firmware on a hardware timer at **12.5 Hz**, recorded on the phone and then
   on the OV9281 (MJPEG is intra-only, so no P-frame smoothing). Gives a second true
   positive and a test of the blink-rate argument.
4. 60 s of beacon-free background per terrain (bank in the Phase 2 entry), to resolve
   FA rates near 0.01/Mpx.s instead of ~0.27.

## 2026-11-18: Phase 5, IR or visible beacon for the OV9281 (experiments/ir_decision.py)

Everything here is **modelled** (coarse spectra, +/-2x; assumed visible QE; typical
LED efficiencies +/-30%) unless marked *measured*. The decision-matrix scores are
judgements; the weights are printed by the script and can be changed.

**1. Contrast is not the bottleneck in daylight at 9 m.** Required on-axis intensity
for a pre-codec contrast C = 0.3 (Phase 2: ~12 DN post-codec on ~90 DN grass gives
Pd ~0.6; MJPEG keeps ~60%, so C ~0.2 is needed; 0.3 adds margin): **0.08-6 mW/sr**
across all options and grounds. In electrical power (45-degree half-angle optic):

| Option | Grass | Concrete | Asphalt | Soil | 9 m lateral offset (44 deg): grass / concrete |
| --- | --- | --- | --- | --- | --- |
| A 660 nm + 660/50 BP | 0.3 mW | 2.2 | 0.6 | 1.3 | 0.7 / 4.3 mW |
| B 850 nm + 850/50 BP | 2.8 | 1.9 | 0.5 | 1.4 | 5.5 / 3.7 |
| C 940 nm + 940/50 BP | 1.3 | 0.9 | 0.3 | 0.7 | 2.5 / 1.8 |
| D 630 nm, no filter | 12 | 20 | 5.5 | 12 | 24 / 40 |
| E 850 nm, no filter | 17 | 27 | 7.5 | 16 | 33 / 54 |
| F 940 nm, no filter | ~34 | ~55 | ~15 | ~32 | ~66 / ~108 |

A 1 W-class emitter (190-245 mW/sr with a 45-degree optic) gives C = 9-55 even
*without* a filter (D: 24 on grass, 15 on concrete; F: 9 / 5.5), and 100-1200 with one
(the core saturates; the blink is still a ~150 DN step). Field cross-check
(*measured*, first 2026-11-18 entry): the indicator LED, 80 degrees off-axis, 11 m,
through the phone's IR-cut filter, gave C ~0.13 vs ~0.1 predicted.

**2. The background noise favours a faster blink (measured).** Residual noise power
(after registration and drift removal, this clip) at 0.9-1.1 Hz is **26x** (grass),
**21x** (foliage) and **23x** (edges) the power at 10-14 Hz, and 50-70x the power at
25 Hz. A 10-14 Hz beacon should therefore gain roughly sqrt(21-26) = **4.6-5.1x in
matched-filter SNR** over 1 Hz for the same LED and duration, and 7.5 s then holds
~90 cycles instead of 7.5. The Phase 1 false hits are motion-locked oscillations
below ~1.5 Hz: a 1 Hz beacon sits in the worst band. Not yet measured: how 100 FPS
sampling, exposure and MJPEG treat a 12 Hz step (8 samples per cycle).

**3. Decision matrix** (1-5; full table from `ir_decision.py`):

| Criterion (weight) | A 660+BP | B 850+BP | C 940+BP | D 630/660, no filter | E 850, no filter | F 940, no filter |
| --- | --- | --- | --- | --- | --- | --- |
| contrast over vegetation (0.30 x veg fraction), 5 mW/sr indicator | 5.0 (C 17.9) | 3.8 (2.5) | 4.5 (5.4) | 2.6 (0.64) | 2.2 (0.41) | 1.6 (0.21) |
| contrast over man-made ground (0.30 x the rest) | 4.4 (5.2) | 4.6 (6.3) | 5.0 (12.7) | 2.7 (0.73) | 2.3 (0.47) | 1.7 (0.23) |
| camera keeps other duties (0.15) | 2 | 2 | 2 | 5 | 5 | 5 |
| background clutter in band (0.12) | 4: grass dark, flat | 2: vegetation bright, textured in NIR | 3 | 2 | 1: 74% of the grass signal is NIR | 1 |
| sun glints (0.08) | 2: glint/ground worst over dark grass | 3 | 4: solar water-vapour dip | 2 | 2 | 2 |
| optics: QE, M12 focus shift, filters (0.08) | 3: one 660/30 disc found | 4 | 3: QE half of 850 | 4 | 4 | 4 |
| eye safety (0.08) | 5: visible, blink reflex | 3: invisible | 3 | 5 | 3 | 3 |
| not visible to people (0.05) | 2 | 4: faint red glow | 5 | 2 | 4 | 5 |
| LED power, cost (0.07) | 4 | 5 | 4 | 4 | 5 | 4 |
| codec (0.04), haze over 9 m (0.03) | 3, 3: equal on a mono sensor | | | | | |

Weighted totals (vegetation fraction 0 -> 1):

| Case | A | B | C | D | E | F |
| --- | --- | --- | --- | --- | --- | --- |
| indicator LED, shared camera | 3.50-3.67 | 3.48-3.24 | **3.70**-3.54 | 3.28-3.24 | 3.05-3.02 | 2.85-2.82 |
| indicator LED, dedicated camera | 3.77-**3.96** | 3.74-3.45 | **4.00**-3.81 | 2.97-2.93 | 2.71-2.67 | 2.47-2.43 |
| 1 W emitter, shared camera | 3.67 | 3.60 | 3.70 | **3.96** | 3.85 | 3.83-3.80 |
| 1 W emitter, dedicated camera | 3.96 | 3.88 | **4.00** | 3.78 | 3.65 | 3.62-3.59 |

The spread between the top options is 0.1-0.4 on a 5-point scale, inside the
uncertainty of the judgements. The *conditions* decide, not the totals.

**4. Recommendation (conditional).**

1. **Default: visible deep red (630-660 nm), high power (0.5-1 W, 45-60 degree optic),
   OV9281 without a filter, blinking at ~10-14 Hz.** Use this when the drone camera
   also navigates, maps or watches people, or when it is fine (or desirable) that
   people see the beacon. Modelled C >= 15 over grass and concrete at 9 m within
   +/-45 degrees; eye-safe; no optics changes; one camera. Risk: sun glints and
   clutter are not suppressed optically, so the temporal code must do all the
   rejection; the faster rate is what makes that feasible.
2. **If people must not see the beacon: 940 nm.** A 1 W emitter without a filter still
   gives C ~9 (grass) to 20 (asphalt). With a 940/50 bandpass on a dedicated camera it
   is the best option over mixed or man-made terrain and the most glint-resistant.
   Avoid 850 nm: it shows a red glow and has the worst vegetation clutter, while its
   2x QE advantage over 940 isn't needed.
3. **If there is a dedicated beacon camera and the terrain is mostly vegetation
   (> ~60%): 660 nm + 660 bandpass.** It has the highest modelled contrast over grass,
   but glints are relatively brighter over dark grass, and it is weakest over concrete.
4. **No bandpass on a shared camera.** It blinds the camera for its other duties.
   Options: (a) a second small camera with the filter (needs a second USB stream);
   (b) a dual-band visible+850 filter (passes visible, cuts 700-800 nm, ~60% at
   850 nm); it doesn't remove the NIR vegetation signal at 850, so it is of little use
   here; (c) a split filter over half the sensor: hard in an M12 holder and wastes
   half the field.
5. **Eye safety.** The power actually needed is tiny (<= 6 mW/sr for C = 0.3), well
   inside the IEC 62471 exempt group. A 1 W IR emitter at ~220 mW/sr exceeds the
   simplified cornea/lens IR limit (100 W/m^2, t > 1000 s) only closer than ~47 mm. The
   retinal thermal limit for IR (no blink reflex) was not evaluated: keep IR at or
   below ~250 mW/sr, mount it away from faces, and label it. Visible avoids the issue.
6. **Waveform.** 10-14 Hz, not a multiple or sub-multiple of 100/120 Hz mains flicker
   or of a codec keyframe rate (OV9281 MJPEG has none; the phone at a 1 s GOP does).
   Example: **12.5 Hz** (40 ms ON / 40 ms OFF, 8 frames per cycle at 100 FPS). Drive it
   from an ESP32 hardware timer (LEDC or gptimer, crystal-accurate to ~20 ppm), not
   `vTaskDelay` + `ESP_LOGI`, which gave the measured 0.990 Hz. For several beacons:
   an 8-15 bit ID as Manchester code at ~25 chips/s (the injector supports codes; a
   code template bank for the detector is not built yet).

**5. The cheapest physical experiment that would settle it.** At one measured
distance (9 m, ideally from above: a second-floor window, a pole or the drone;
otherwise horizontal across a lawn with the LED on a ground board), in daylight, over
grass and then concrete:

- LEDs on star boards with 45-60 degree optics: 660, 850 and 940 nm 1 W class, plus
  the existing red indicator for reference; ESP32 hardware-timer blink at 12.5 Hz and
  1 Hz; all at the same measured drive current.
- OV9281 B0332 with no filter, then with M12-size bandpass discs behind the lens
  (Commonlands lists CBP660 660/30, CBP850, CBP940, ~$9-12 each), refocused per filter.
- 30 s per (LED x filter x background); fixed exposure with the ground at mid-gray;
  MJPEG at highest quality; plus 60 s with all LEDs off (background bank).
- Measure ON-OFF DN and ground DN -> contrast C, saturation; run `gls-shape` and the
  learned detector for rank and margin. This also measures the OV9281's visible QE
  and MJPEG loss, the two largest unknowns in the model.

**Parts list (not purchased; ask before buying).** Rough prices, to be checked:

| Item | Qty | ~Price |
| --- | --- | --- |
| 660 nm deep-red 1-3 W LED on a 20 mm star + 60-degree lens | 2 | $5-15 |
| 850 nm 1 W IR LED on a star (OSLON / SFH 47xx class, ~230 mW/sr at 1 A for the SFH 41747B) + lens | 2 | $5-15 |
| 940 nm 1 W IR LED on a star (OSLON / SFH 48xx class) + lens | 2 | $5-15 |
| constant-current drivers (350-700 mA) or a MOSFET + resistor per LED | 3 | ~$10 |
| M12-size bandpass discs 660/30, 850, 940 (Commonlands CBP660, CBP850, CBP940) | 1 each | ~$30 |
| spare M12 lenses to glue filters to (keeps the original clean) | 2 | $10-20 |
| 18% gray card, laser distance meter | 1 | $10-30 |

## 2026-11-18: Phase 4 follow-up, codec-matched retraining (models/trained/learned-codec)

`learned-codec` = the `learned-base` recipe plus three raw-path injection sets through
x264 baseline 8 Mbps, gop 100 (phone proxy): two gray-LED sets (8-128 DN pre-codec)
and one red-LED set (`red_phone` colour, 24-320 DN pre-codec), 828 extra positives.
Real-LED window excluded from all training, as before. Run with the memory fixes
(peak GPU 11.5 GB; free RAM >= 14.9 GB; one clean OOM in the stabilizer's fill-in step
fixed by chunking).

| Model | CV AUC | Real LED rank | Margin | FA at LED's score | Pfa per 7.5 s frame |
| --- | --- | --- | --- | --- | --- |
| learned-base (fast path only) | 0.966 | 5 | -1.53 | 0.056/Mpx.s | 0.26 |
| **learned-codec** (+ x264 8M) | 0.962 | **3** | **-0.74** | **0.019/Mpx.s** | **0.097** |
| ols_z (reference, uncalibrated) | - | 1 | +5.0 | - | - |

- Codec-matched positives help, as the Phase 4 diagnosis predicted, but the real LED
  is still not #1. The two competitors above it are foliage points (307, 326) and
  (282, 317).
- The trade: on uncompressed (fast-path) injections the strict-threshold Pd fell (16 DN:
  0.90-1.00 -> 0.33-0.39), while on x264 8M injections it is 0.69-0.73 at 24 DN and
  0.88-0.91 at 32 DN. A model tuned to one codec. The base model for the OV9281
  (MJPEG, intra-only) should be trained on MJPEG injections, not x264.
- Still one true positive. The next real gain needs the new recordings (night shot
  list: LED-on / LED-off pairs per spot, distance, tape level and encoder).

## 2026-11-18: beacon firmware v2 for the next recordings (../dbvf_mock_active_ir_beacon)

Built (ESP-IDF v6.1, ESP32), not yet flashed. v1 is kept as
`main/dbvf_mock_active_ir_beacon_v1_vtaskdelay.c.orig`.

- Blink envelope from `esp_timer` (crystal, ~20 ppm), 50% duty, no logging in the timing
  path. Rates: **1.0 Hz** (comparable with the first clip) and **12.3 Hz** (Phase 5:
  residual noise 21-26x lower than at 1 Hz; 12.3 rather than 12.5 so the edges don't lock
  to the 100 FPS frame clock; away from the 20 Hz alias of 120 Hz lights).
- Brightness by PWM: 39 kHz carrier, 11 bits, gated by the envelope; linear in duty
  because the peak current stays fixed. With the board's 340 ohm resistor (~4.1 mA
  full): levels 100 / 25 / 6.25 / 1.56 / 0.39 / 0.10 % = 4.1 / 1.0 / 0.26 / 0.064 /
  0.016 / 0.004 mA average (x4 steps). At the dimmest levels the pulses are 25-100 ns:
  fine for millisecond exposures (night), questionable for ~0.1 ms daylight exposures.
- BOOT button: short press = next brightness level (feedback: level+1 quick flashes),
  long press (>= 1 s) = next rate (rate index + 1 long flashes). Mode saved in NVS.
- Detector side: decoys now scale with the blink rate (`core.decoys_for`; 12.3 Hz ->
  8.73 / 10.21 / 14.88 / 16.85 / 18.82 Hz; 1 Hz unchanged) and the GLS band extends
  to >= 3.2x the rate (37 Hz for 12.3 Hz).

## 2026-11-18: streaming GPU detector (pipeline/stream_detect.py)

**Design.** One pass, GPU memory independent of clip length: the matched filter only
needs per-pixel running sums (correlations with cos/sin at each searched frequency and
its harmonics 1, 3, 5, 7; with the nuisance regressors; the sum of squares) plus a Welch
noise spectrum on a 2x2-binned grid, so no stabilized stack is stored (the old pipeline
held 4-18 GB on the GPU). Decode reads the Y plane with threaded PyAV; registration is
ORB on CPU threads + GPU Hamming matching (one matmul) + OpenCV RANSAC; residual dense
flow is OpenCV DIS (medium) at half resolution on 6 worker threads, overlapped with the
GPU stream; statistics are computed at the end for 50 phases, the frequency offsets and
both blink rates. Scores: `ols` (as gpu_detect.py), `olsn` (OLS standardized per
frequency group by its own median/MAD, a CFAR normalization motivated by Phase 1),
`gls`/`shape` (whitened; experimental). Optional probe of the top candidates;
`experiments/point_spectrum.py` (open 0.3-49 Hz scan at a point) and
`experiments/cross_clip.py` (map a position between clips of one scene) support label
checks.

Background reading that shaped it: UAV blinking-marker systems detect bright points
per frame and then decode blink sequences (UVDAR, ctu-mrs/uvdar; AMT, arXiv
2502.01172); faint targets instead call for integration before detection (track-
before-detect / spatiotemporal clutter filtering in infrared small-target work) and
per-pixel lock-in demodulation (quadrature lock-in imaging, arXiv 2105.08524). Kornia's
GPU RANSAC is reported slower than OpenCV for single pairs, so RANSAC stays on CPU.

**Validation on the original daytime clip** (747 frames, 1 Hz, +/-3% search):

| | old pipeline | stream_detect |
| --- | --- | --- |
| time (decode + register + flow + detect) | ~4-5 min | **12-13 s** (registration 7 s, stream 3 s at ~270 fps) |
| real LED, OLS z / rank / margin | 27.6 / 1 / +5.0 | **28.7 / 1 / +7.0** |
| real LED, `olsn` | - | 11.24, rank 1, above every decoy maximum (9.53); FA <= 0.016/Mpx.s (resolution limit) |

- Bugs found and fixed on the way: (1) the OLS noise variance included the LED's own
  power (deflates strong signals; the old code subtracts the fit); (2) a GPU tile
  Lucas-Kanade aligner could not replace dense flow: with the homography alone the LED
  pixel fluctuates 15.9 DN RMS next to the laptop edge, with half-res DIS 4.7 DN
  (old full-res DIS 4.6 DN). DIS stays, threaded; the tile aligner is an option only.
- Disclosure: the real LED was used diagnostically while debugging, and the PSF-blur
  default (off) was chosen after it lowered the LED (22.2 vs 28.7). The day clip is
  therefore no longer a clean held-out test for this pipeline; the night clips are.
- `gls`/`shape` rank the day LED ~100-160 (few Welch segments on 7.5 s make the noise
  weights unreliable; and its waveform is codec-smoothed). Not recommended yet.

## 2026-11-18: night recordings, nine clips, one scene (stream_detect.py on full 61 s clips)

**Data.** User recordings at night, same lawn/sidewalk scene as the first clip, lit by
streetlights; phone handheld (CALM / TURBULANT motion), shipped encoder (~8 Mbps,
1 s GOP), firmware v2 (crystal timing). Labels from file names: HIGH/DIM x SLOW (1 Hz)
/ FAST (12.3 Hz), NONE, UNSURE; the user warned labels may be wrong, that some clips
lost 1-2 frames, and that in one clip the LED left the frame for a while. 8 clips are
~61 s at 1280x800 (letterboxed source 1280x720; no dark rows detected), one is 7.6 s.

- Measured: frame timing 100.000 fps; one dropped frame each in HIGH_SLOW_TURBULANT
  (after frame 4678) and NONE_TURBULANT (after 4689). The detector uses the real
  timestamps, so a drop does not shift the expected blink phase.
- Speed: 70-81 s per 61 s clip end to end (registration 27-37 s, streaming at 227-279
  fps, scoring ~17 s); peak GPU 9.2 GB, free RAM >= 13.3 GB. Both rates searched
  (1 Hz: 3 offsets over +/-0.5%; 12.3 Hz: 21 offsets over +/-0.5%).

**Results** (whole frame, blind; then the beacon position from HIGH_SLOW_CALM mapped
into each clip by mean-image registration and read there):

| Clip (label) | Whole-frame top hit, rate | OLS z at LED (decoy max) | `olsn` at LED (decoy max) | Top hit vs LED position | Open-scan frequency, step | Verdict |
| --- | --- | --- | --- | --- | --- | --- |
| HIGH_SLOW_CALM 61 s | 1 Hz | 380 (23.4) | 183 (7.9) | 0.0 px | 1.000 Hz, 76 DN, 62/62 cycles | label correct |
| HIGH_SLOW_CALM 7.6 s | 1 Hz | 102 (22.6) | 49 (9.4) | 1.7 px | - | label correct |
| HIGH_SLOW_TURBULANT | 1 Hz | 267 (35.5) | 132 (12.8) | 2.4 px | 1.000 Hz, 18 DN, 61/61 | correct; see below |
| DIM_SLOW_CALM | 1 Hz | 133 (27.7) | 62 (9.0) | 0.5 px | 1.000 Hz, 4.7 DN, 61/61 | correct |
| **HIGH_FAST_CALM** | **1 Hz** | 79.5 (29.0); 12.3 Hz: 3.2 (6.2) | 35 (9.5) | 4.4 px | **1.000 Hz, 5.7 DN**, no 12.3 Hz energy | **label wrong: slow and dim** |
| DIM_FAST_CALM | **12.3 Hz** | 16.3 (6.7); 1 Hz: 14.6 (23.7) | 28.6 (7.9) | 4.3 px | **12.300 Hz, 0.60 DN**, 765 cycles, every 5 s block | correct |
| NONE_CALM | none above decoys | 9.2 (29.7) | 2.1 (10.4) | (top hit 212 px away) | - | correct: no beacon |
| **NONE_TURBULANT** | **1 Hz** | 46.5 (25.8) | 19.0 (8.7) | 3.7 px | **1.000 Hz, 2.9 DN**, 61/62 cycles | **label wrong: beacon on (dim, slow)** |
| UNSURE | none at the LED (a 12.3 Hz hit 18 px away: no 12.3 Hz line in its spectrum, chance) | 1 Hz 10.7 (27.9); 12.3 Hz 3.6 (6.6) | 2.9 / 2.6 | - | noise only (0.16 DN) | **no beacon detectable** (off, or far below 0.6 DN) |

- **Every positive detection is the same physical object**, 0.5-4.4 px from the beacon
  position across all clips, at an exact 1.000 or 12.300 Hz with a square-wave harmonic
  pattern (odd harmonics strong, even weak). Crystal timing of firmware v2 confirmed.
- **Blind whole-frame detection works on all 7 beacon-on clips**: in each the beacon is
  the #1 target-frequency hit and above every decoy maximum of that clip (decoy-
  calibrated FA at the beacon <= 0.002/Mpx.s, the resolution limit of 61 s). The 2
  beacon-free clips (NONE_CALM, UNSURE) have no hit above the decoy maximum at either
  rate, i.e. no false alarm at that threshold.
- **The faster blink is measurably better.** At 12.3 Hz the whole-frame background of
  raw OLS z tops out at 5.3-6.8 in every clip, close to the white-noise null maximum
  (~5.7 for this statistic); at 1 Hz the same footage gives background maxima of 19-30.
  A 0.60 DN step at 12.3 Hz was detected at z 16 with `olsn` 28.6. (Why that step is
  8x smaller than DIM_SLOW's 4.7 DN at the nominally same brightness is open: the phone
  encoder smoothing fast changes, or another unintended brightness step.)
- **Labels: 2 of 9 wrong, both explicable.** HIGH_FAST blinked at 1 Hz with a dim-level
  step (5.7 DN, like DIM_SLOW's 4.7): consistent with a long press (rate change) held
  under 1 s and counted as a short press (brightness step). NONE_TURBULANT had the
  beacon on (dim, 1 Hz). The detector flags both without being told.
- **LED leaving the frame:** HIGH_SLOW_TURBULANT. The beacon position is outside the
  camera frame at ~19.9-20.1 s (19 frames), and registration failed during fast motion
  at 1.7-4.1 s and 5.9-6.6 s (189 frames used the nearest good homography), where it
  may also have been out of view. Detection was unaffected (coverage 0.995, z 267).
  The detector now scores pixels in view for >= 50% of frames (was 90%).

**Caveats.** One scene and one night; streetlit grass, not the drone's daylight nadir
view. Labels for HIGH_FAST and NONE_TURBULANT are inferred, not confirmed by the
serial log. The decoy-calibrated FA rates are lower bounds set by the clip length. Not
yet done: the learned detector on these clips (it needs features from full time series;
the probe pass now provides them for top candidates), and windowed runs to time-resolve
partial visibility.

## 2026-11-19: learned detector on the night clips, and tracked videos

**Learned model on night windows** (experiments/night_learned.py). The learned model needs a
stabilized stack in memory, so each 61 s clip was cut to one 7.47 s window in its middle
(the training length), stabilized into a single-channel luma stack (1.5 GB at 1280x800;
core.py now supports 1-channel stacks), and the beacon position from the full-clip run
was mapped into the window. Whole-frame rank of the beacon (margin over the best
background maximum) at its true blink rate:

| Clip (true rate) | ols_z | gls-shape | learned-codec |
| --- | --- | --- | --- |
| DIM_FAST (12.3 Hz, 0.6 DN) | **#1** (+0.6) | #127 | #655 |
| DIM_SLOW (1 Hz) | **#1** (+23.0) | #33 | #152 |
| HIGH_FAST label, really 1 Hz dim | **#1** (+23.6) | #4 | #2 (-0.4) |
| HIGH_SLOW_CALM (1 Hz) | **#1** (+39.3) | #1 | #1 (+1.2) |
| HIGH_SLOW_TURBULANT (1 Hz) | **#1** (+52.8) | #1 | #1 (+2.1) |
| NONE_TURBULANT label, beacon on (1 Hz) | **#1** (+8.8) | #63 | #1 (+2.3) |
| NONE_CALM, UNSURE (no beacon) | nothing at the beacon position (rank > 1400) | same | same |

- **Plain OLS (no learned parameters) ranks the beacon #1 in all 6 beacon-on windows;
  the learned model in 3 of 6, gls-shape in 2 of 6.** Even 7.5 s of the 0.6 DN 12.3 Hz
  beacon is ranked #1 by OLS, though only by +0.6 (the full 61 s gives z 16).
- The learned model (trained only on synthetic LEDs injected into the one daytime clip,
  plus x264 re-encodes) does not transfer to night footage: it misses DIM_SLOW (#152)
  where OLS wins by +23, and it scores the 1 Hz DIM_SLOW beacon fairly high at 12.3 Hz,
  which a correct model should not. Likely causes: scene features (brightness,
  gradient) and noise statistics learned from one daytime scene; training waveforms
  at 1 Hz only. Conclusion: do not use the learned model until it is retrained on
  injections into many real backgrounds, with the measured night waveforms, and tested
  on held-out scenes.
- One scoring fix on the way: learned maps are sparse (one candidate per 11x11
  neighbourhood), so the beacon is read within 8 px, not 4 (the first DIM_SLOW readout
  showed "no candidate" for that reason; corrected value above).
- Resources: peak GPU 10.4 GB, free RAM >= 9.4 GB; ~75 s per learned run (candidate
  features on CPU).

**Tracked videos** (pipeline/render_track.py; streams the clip, follows the point with
the saved homographies + residual flow): raw frame with a box (red = predicted ON),
stabilized x7 crops, live brightness trace vs the predicted square wave, and a
phase-folded average that builds up over the segment. Six 10-12 s segments rendered:
HIGH_SLOW_CALM (76 DN step, trace matches the prediction exactly), HIGH_SLOW_TURBULANT
15-25 s (beacon leaves the frame at ~20 s), DIM_SLOW, DIM_FAST (invisible per frame; the
fold shows +0.56 DN after 141 cycles), and the two mislabelled takes.

## 2026-11-19: simulation study: coded beacons, constellations, close-range pose; and prior-art research

Prompts: `docs/history/prompts/research-simulation.md`, `docs/history/prompts/research-staged-architecture.md`
(run by two research agents in parallel). Code: `pipeline/codes.py` (square, Manchester,
m-sequence, Gold codes, exposure/rolling-shutter sampling), `pipeline/fold_detect.py`
(streaming epoch-folding detector for any periodic waveform, random-code decoys),
`experiments/code_study.py` (inject coded LEDs / unresolved constellations into real
footage along the measured camera motion, optional x264 re-encode),
`experiments/pnp_study.py` (close-range constellation pose Monte Carlo).

**1. Close-range pose (modelled; Monte Carlo, OV9281 pinhole, focus 3 m f/2, LED 40 DN at
9 m falling as 1/h^2 and clipping, 3 DN noise, 10 frames averaged, 0.3 m/s motion, 4 ms
exposure, tilt +/-10 deg, 200 trials per cell).** Lateral camera-position error, median
(95th percentile), and % gross (>5 cm or >3 deg):

| Height | flat 5-LED, 20 cm | **5-LED, one LED raised 0.4 s, 20 cm** | raised, 30 cm | single blob + 1 deg attitude error |
| --- | --- | --- | --- | --- |
| 1 m | 0.34 cm (1.3), 0% | 0.08 cm (0.2), 0% | 0.05 cm (0.1), 0% | 1.7 cm |
| 2 m | 1.2 cm (4.5), 4% | 0.44 cm (0.8), 0% | 0.26 cm (0.5), 0% | 3.5 cm |
| 3 m | 2.0 cm (9.1), 12% | 0.80 cm (1.5), 0% | 0.58 cm (1.0), 0% | 5.2 cm |
| 5 m | 4.1 cm (13), 39% | 1.6 cm (3.7), 0% | 1.3 cm (2.2), 0% | 8.7 cm |
| 9 m | 16 cm (368), 93% | 6.1 cm (13), 58% | 3.9 cm (7.7), 29% | 15.7 cm |

- Flat layouts: pose is good while spacing/height >~ 0.07 (5 cm to ~0.7 m, 10 cm to ~1.5 m,
  20 cm to ~3 m); at 9 m no flat layout beats one blob + the drone's attitude.
- **Raising one LED off the plane removes the mid-range failures** (20 cm raised: 0% gross to
  5 m). Resolving the planar two-solution ambiguity with a gravity prior did not help
  (42% vs 43% gross at 5 m): a far flat layout is ill-conditioned, not just ambiguous.
- At 0.5 m a 30 cm layout leaves the 70 deg view 77-80% of the time: a small inner layout is
  needed for the last half metre (nested). Saturation did not break centroids here
  (symmetric clipping); bloom/defocus asymmetry is not modelled.

**2. Far-range detection of waveforms on real footage (measured on a real beacon-free 61 s
night clip with synthetic LEDs along its real motion; 5 ms exposure, 8 ms rolling readout,
5 sites per cell, same folding detector and random-code decoys for all).** Median z;
Pd at a decoy-calibrated 0.01 FA/Mpx.s:

| Waveform | 0.5 DN | 1 DN | 2 DN | after x264 8M: 1 / 2 / 4 DN | best false hit on this template (decoy p99.9) |
| --- | --- | --- | --- | --- | --- |
| square 1 Hz | 8.2, Pd 0 | 22, Pd 0.8 (rank 2) | 52 | 7.4 / 15.8 / 26 (rank 2) | **23.9** (11.6) |
| square 12.3 Hz | 2.0 | 32, Pd 1 | 46 | **2.3 / 3.5 / 7.6** | 4.7 (6.0) |
| m-seq 63 @ 25 chips/s | 5.9 | 26, Pd 1 | 36 | 4.7 / 8.2 / 15 | 9.4 (9.7) |
| Manchester(m-seq 31) @ 25 chips/s | 3.5 | 23, Pd 1 | 23 | 3.7 / 6.1 / 11 | 6.2 (10.4) |
| 4 LEDs ~2 px apart, 4 Gold codes | 6.0 | 12, Pd 0.6 | 24 | 6.3 / 7.7 / 12 | 9.2 (9.7) |
| **4 LEDs ~2 px apart, one shared code** | **16, Pd 1** | 32 | 55 | **7.9 / 17 / 30** | (as m-seq) |

- **Scene clutter matches square waves, not codes.** On the 1 Hz template the scene's best
  false hit (23.9) is twice the random-code decoy level: real 1 Hz clutter (keyframes,
  sway). For the codes the best false hit equals the decoy level: nothing in the scene
  resembles the code.
- Raw sensitivity: fast square >~ m-sequence ~ Manchester (as predicted from the measured
  noise spectrum: x3.1, x2.3, x2.7 vs square 1 Hz); site-to-site z varies 10-58 at equal
  amplitude, so per-cell medians are noisy (sites were not paired across waveforms).
- **Shared code beats per-LED codes for far detection (~2.5x z):** identical codes add
  coherently; the sum of different Gold codes only partly; even a single Gold code
  template scores the 4-code blob better than the summed template (13.6 vs 8.4).
- **The phone's H.264 erodes fast waveforms:** z kept after x264 8M ~30% at 1 Hz, ~7-8% at
  12.3 Hz, ~16-26% for the 25 chips/s codes. This explains the night clips' 8x smaller
  step at 12.3 Hz (inter-frame prediction never converges on a step lasting ~4 frames).
  The OV9281's MJPEG is intra-only, so this mechanism should be absent there (to verify
  with an MJPEG arm).

**3. Research findings (agents; sources in their reports, key ones listed).**
- *Simulation stack:* extend the real-footage injector (exact exposure integration, Poisson-
  Gaussian + DSNU/PRNU noise, PSF/defocus/saturation, real codec in the loop) and an
  analytic constellation/PnP model; Blender only as an optional photoreal cross-check
  (animated emission is not motion-blurred within a frame); Isaac Sim's RTX camera exposes
  "instantaneously" (no pulse integration) and is heavy on VRAM; PX4's precision-landing
  simulation is Gazebo-Classic IR-LOCK only (end of life). Pitfalls: rotor vibration
  measured at 11.6-13.4 Hz on one airframe (ISPRS 2012), close to 12.3 Hz; 39 kHz PWM may
  alias at very short daylight exposures; phone rolling-shutter/H.264 conclusions do not
  carry over to a global-shutter MJPEG camera.
- *Prior art:* every documented field system is staged by range (PX4/ArduPilot precision
  landing: search, approach, descend, blind final; MBZIRC teams: far and near detectors;
  RPG LED pose: brute-force init then ROI tracking; UVDAR: detect, track, decode; catamaran
  landing: colour blob above 1 m, AprilTags below). None used one all-range or end-to-end
  learned model in a documented field result. Dominant failures: **sun glare / glints**
  (all outdoor failures in Keipour et al. 2021; IR-LOCK false locks on metal and cars) and
  **the last metre** (pad leaves the field of view: every failure in the catamaran study;
  IR-LOCK lost below ~0.5 m). Advice: one shared pad code far, identify LEDs by geometry
  near (per-LED decoding needs clean multi-frame tracking, which breaks with motion and
  merging: UVDAR/AMT); asymmetric, non-coplanar, nested layouts (RPG requires
  non-coplanar LEDs); short cyclic codes (UVDAR: codes >= 39 bits failed from clock bit
  slips without sync); altitude-gated handoff with hysteresis, Kalman coasting, bounded
  retries, blind final descent below ~0.2-0.3 m; narrow bandpass + short exposure against
  glare. Reusable: ctu-mrs/uvdar (BSD-3), TimLakemann/ami (BSD-3), PX4 precland (BSD-3),
  ArduPilot AC_PrecLand (GPL-3), uzh-rpg monocular pose estimator (GPL-3), OpenCV IPPE.

**Design implications (combining 1-3).** Far: one shared code on all LEDs, spread
(m-sequence family) rather than a single tone, chip rate as high as the camera's codec
preserves (for the OV9281 MJPEG likely 25 chips/s; for phone H.264 slower is safer).
Near: >= 5 LEDs, asymmetric, at least one raised ~0.4x spacing, ~20-30 cm outer plus a
~6-10 cm inner cluster; LED identity from geometry, optional one distinct LED to break
symmetry. Handoff by rangefinder altitude with hysteresis. First risks to test:
daylight glare with/without bandpass, last-metre view and saturation, handoff under motion.

Caveats: one night clip as background; 5 sites per cell; no drone vibration, daylight,
glare, or MJPEG arm yet; close-range model ignores asymmetric bloom, lens distortion and
occlusion; constellation far tests used a 2 px spacing only.

## 2026-11-19: codec arm for the OV9281: MJPEG (experiments/code_study.py --arm mjpeg-q3 / mjpeg-q8)

Same clip, sites, waveforms and detector as the x264 arm; frames re-encoded with intra-only
MJPEG at a fixed quantizer (q3: 56 Mbps, q8: 32 Mbps; the OV9281's real quality setting is
unknown). z kept relative to the no-codec arm at the same injected amplitude (1 / 2 DN):

| Waveform | x264 8M, 1 s GOP | MJPEG q3 | MJPEG q8 |
| --- | --- | --- | --- |
| square 1 Hz | 33% / 30% | 37% / 28% | 24% / 16% |
| square 12.3 Hz | 7% / 8% | 23% / 36% | 10% / 18% |
| m-seq 63 @ 25 chips/s | 18% / 23% | 34% / 42% | 17% / 21% |
| Manchester(m-seq 31) @ 25 chips/s | 16% / 26% | 37% / 74% | 20% / 35% |
| 4 LEDs, shared code | 25% / 31% | 60% / 65% | 29% / 31% |

- **The fast-waveform penalty is an inter-frame (H.264) effect:** with MJPEG the 12.3 Hz square
  and the 25 chips/s codes keep about the same fraction as 1 Hz, 3-5x more than under x264.
  For the OV9281 the faster/coded beacons keep their advantage.
- MJPEG still loses ~60-70% of z on 1-3 px blobs at q3 (on footage that was already
  compressed once by the phone), about half again at q8: set the camera's MJPEG quality
  as high as USB bandwidth allows, and measure its real loss with a bench capture.
- Detection thresholds (Pd >= 0.8 at 0.01 FA/Mpx.s), MJPEG q3: shared-code 4-LED cluster
  ~1 DN per LED; 12.3 Hz, m-seq, Manchester ~1-2 DN; square 1 Hz 2-4 DN (scene clutter on
  its template is again ~2x the decoy level; for the codes it equals the decoy level).
- Caveat: 5 sites per cell, unpaired across waveforms; z varies ~5x between sites.

## 2026-11-19: constellation spacing, handoff plan, beacon template v0.1, firmware v3

**Spacing study (modelled; experiments/pnp_study.py, raised 5-LED layout, 200 trials per
cell, same camera/noise model as before).** Median lateral error (% gross failures):

| Span | 0.3 m (out of view) | 2 m | 3 m | 5 m | 7 m | 9 m |
| --- | --- | --- | --- | --- | --- | --- |
| 8 cm | 0.0 cm (8%) | 1.25 | 2.2 (0%) | 4.3 (43%) | 8.4 (75%) | fails; merges to one blob |
| 12 cm | 0.0 (18%) | 0.81 | 1.4 (0%) | 2.9 (10%) | 5.9 (61%) | fails |
| 15 cm | 0.0 (42%) | 0.60 | 1.1 (0%) | 2.2 (4%) | 4.6 (43%) | fails |
| 20 cm | 0.0 (92%) | 0.46 | 0.9 (0%) | 1.7 (0%) | 4.1 (34%) | fails |
| 25 cm | n/a (100%) | 0.35 | 0.7 (0%) | 1.5 (0%) | 3.0 (12%) | fails |

- With pose handoff at ~4 m, a ~15 cm span gives ~1-2 cm; 20 cm only extends pose to ~5-6 m.
- No span gives pose at 9 m; only <= ~8 cm spans look like one point from 9 m, and those fail
  for pose beyond ~3 m. Every span leaves the view somewhere below ~0.3-0.5 m: a nested
  design (outer ~15 cm ring + inner ~5 cm cluster) is needed for the last half metre.

**Template v0.1** (`docs/hardware/BEACON_TEMPLATE.md`): 5-LED asymmetric outer ring, 157 x 144 mm, one
LED raised 60 mm, pairwise distances all >= 9 mm apart (search for the largest minimum gap,
for geometry-based LED identification); 4-LED inner cluster 42 mm; all LEDs share one pad
code (m-seq 63 or Manchester m-seq 31 at 25 chips/s), pads distinguished by Gold codes,
LEDs identified by geometry; staged handoff by rangefinder altitude with hysteresis
(acquire >= 4 m, track 9 -> 4 m, ring pose < 4 m (leave > 5 m), cluster pose < 0.6 m, blind
final < ~0.15-0.2 m).

**Firmware v3** (`../dbvf_mock_active_ir_beacon`, built with ESP-IDF v6.1, 464 KB, not yet
flashed): one ESP32 RMT TX channel per LED (GPIO 25, 26, 27, 32, 33; inner group GPIO 13),
1 us resolution, pattern looped in hardware (timing immune to CPU and radio activity),
per-LED dimming with the RMT carrier at 39 kHz (6 levels, x4 steps); modes off, steady,
sq1, sq12, mseq63, manch31, gold (shared, pad index), goldper (per LED), optional steady
symmetry-breaker LED; BLE (NimBLE) service 0xFFB0 with a text command characteristic
(0xFFB1) and a state characteristic (0xFFB2, read/notify); BOOT button fallback; NVS
persistence. Verified offline: the firmware's m-sequence, Manchester and Gold generators
reproduce `pipeline/codes.py` bit for bit (a reversed Gold shift was found and fixed).
The ESP32 has no RMT start-sync: channels start back to back (microsecond skew).

## 2026-11-19: compact single-PCB beacon (template v0.2; experiments/pnp_study.py + research agent)

Prompt: `docs/history/prompts/research-compact-beacon.md`. **Modelled** pose accuracy for small raised 5-LED
layouts (median lateral error; yaw = heading about the vertical):
- yaw: median <= 0.24 deg, 95th percentile <= 0.8 deg for every span from 3 to 8 cm at
  heights up to 5 m: the 1-2 deg yaw requirement does not drive size;
- position: a 5 cm span gives 0.33-0.58 cm at 1 m and 0.68-0.84 cm at 1.5 m (raised LED
  10-20 mm, 0% gross); 2-3 m needs a larger span or the rangefinder/IMU;
- raised-LED height: 0.2-0.25 x span (10-12 mm) suffices for pose below ~1.5 m; 0.4 x span
  extends it to ~2 m;
- a 5 cm layout stays in the 70 deg view down to ~0.15 m (~84%).

Research agent (sources in its report; key ones in docs/RESOURCES.md): IR-LOCK MarkOne is a
~100 x 50 mm single-point IR array giving bearing only (range from a rangefinder); NASA AVGS
uses separate long- and short-range targets (+/-12 mm, ~0.2 deg); Faessler et al. 2014 used a
~7-8 cm 4-5 LED non-coplanar target; error-propagation rules: lateral ~ Z sigma_c / f (but in
practice IMU attitude dominates), range ~ Z^2 sqrt(2) sigma_c / (f L), yaw ~ sqrt(2) sigma_c /
(f L / Z); centroid precision can approach ~0.01-0.04 px on unsaturated spots (arXiv
2307.09557), plan 0.05-0.1 px. Common pattern: one bright emitter for acquisition + dim
LEDs for pose, ideally time-multiplexed.

**Conclusion:** a ~50 x 50 mm board (centre far emitter + 4 pose LEDs ~45 mm + 1 raised on a
12-20 mm post) meets 30 ft detection (via the emitter and code), 1-2 deg yaw from ~3 m and
~1 cm below ~1.5 m, if lateral position above 1.5 m comes from point centroid + rangefinder
+ IMU (~3.5 cm per degree of attitude error at 2 m, shrinking with height). Details in
`docs/hardware/BEACON_TEMPLATE.md` (v0.2). Not yet built or measured.

## 2026-11-19: compact layout search (v0.2.1) and the real data needed to calibrate it

Constrained search for the 50 x 50 mm board (details and coordinates in
`docs/hardware/BEACON_TEMPLATE.md`, file `docs/hardware/beacon_layout_v0.2.json`): flat LEDs A-D one per
quadrant, >= 15 mm from the central emitter, >= 14 mm apart, six flat-LED distances >= 4.4 mm
apart; E raised 15 mm. On a 5 cm board the ten distances of all five LEDs can only be
separated by ~2.5 mm, and E's apparent position moves ~2.6 mm per 10 deg of tilt, so LED
identity rests on the four flat LEDs. *Modelled* pose of this exact layout: 0.47 cm at 1 m,
0.82 cm at 1.5 m (0% gross), 2.6 cm at 2 m (7% gross); yaw median <= 0.2 deg to 5 m.

Biggest modelling unknowns, and the recordings that would replace them: centroid noise of
real blobs (static camera over lit LEDs at measured 0.3-2 m, several brightness levels);
camera intrinsics/distortion (checkerboard video); blob size, saturation, bloom and
defocus at 0.15-1 m; glare spread of a bright emitter next to dim LEDs; LED beam pattern and
amplitude vs distance (3, 6, 9 m; 0/30/60 deg). Ground truth: ruler-measured LED positions,
tape-measured camera height and offset.

## 2026-11-19: ProtoCam handoff for beacon capture (document only, no measurements)

Wrote `docs/history/prompts/protocam-handoff-beacon-capture.md`, a brief for another agent working in the
ProtoCam Android recorder. It collects the camera-side facts this project has measured and
turns them into requirements, in priority order:
- P0: a "CV capture" preset (high bitrate, keyframe only at the start or at an interval that
  does not match a beacon period, QP caps, ISP noise reduction, sharpening and stabilization
  off, exposure/ISO/focus fixed for the whole take).
- P0: separating sensor/HAL frame skips from GPU-stage drops, and fixing the GPU drops on the
  1280x720 -> 1280x800 path.
- P0: a lossless Y8 burst or RAW10 crop capture as a pre-codec ground truth.
- P0: per-take sidecar metadata.
- P1: the ESP32 BLE bridge (`DBVF-Beacon`, 0xFFB0/FFB1/FFB2) for machine-recorded labels.
- P1: measuring the reported GPU-path file-size inflation.
- P1: IMU logging and a calibration-capture helper.
- P2: an on-device lock-in preview and MJPEG emulation.
What is measured and what is not: the night clips give direct 720p at ~7.7 Mbps vs GPU
1280x800 at ~8.1-8.3 Mbps, which matches ProtoCam's bitrate formula. The user's report of
"a lot" of inflation has not been reproduced here. The two single-frame gaps happened on GPU
takes with the radios on. Whether they came from the HAL or the GPU stage is not known.

## 2026-11-19: beacon PCB v0.3: localization proof, LED colour, radio chip, battery (experiments/descent_study.py, experiments/power_budget.py)

Everything here is **modelled**. Details and part tables: `docs/hardware/BEACON_PCB_v0.3.md`.

**Localization with the v0.2.1 layout (descent_study.py, 300 trials per height, 9 m -> 0.15 m).**
LED identity comes from geometry only (best of 120 assignments).

Errors modelled: calibration, board manufacturing (placement, post height and tilt),
sloped ground, IMU attitude, rangefinder, blur, defocus, exposure control. Nominal scenario:
attitude 0.5 deg, post tilt 2 deg, slope 5 deg; pessimistic: about 3x each.

- **Misidentification: 0% at every height in all four runs.**
- **Lateral error** (median [p95], cm) of the estimator used at each stage:
  - far stage: blob + rangefinder + attitude;
  - below 1.5 m: gravity-aided PnP (uncalibrated board), or unaided PnP (calibrated board,
    below ~0.7 m).

  | Height | 9 m | 3 m | 1.5 m | 1 m | 0.5 m | 0.3 m | 0.15 m |
  | --- | --- | --- | --- | --- | --- | --- | --- |
  | Nominal | 5.4 [14] | 1.9 [5.1] | 0.88 [2.6] | 0.54 [1.5] | 0.26 [0.74] | 0.14 [0.42] | 0.07 [0.22] |
  | Pessimistic | 15 [46] | 5.4 [15] | 2.9 [7.9] | 1.5 [4.1] | 0.65 [1.9] | 0.41 [1.3] | 0.25 [0.70] |
  | Pessimistic, calibrated board | 15 [46] | 5.0 [14] | 2.6 [7.8] | 1.5 [3.9] | 0.47 [1.0] | 0.19 [0.40] | 0.06 [0.14] |

- **Yaw relative to the beacon** (PnP), wherever the dots resolve (<= 2.5-3 m):
  - nominal: p95 <= 0.9 deg;
  - pessimistic: p95 <= 2.3 deg at 2-3 m and <= 1.3 deg below 1 m.
- **Ablation:**
  - Unaided 6-DoF PnP on the 5 cm target is dominated by manufacturing error, mainly post
    tilt. Removing it improves unaided PnP from 2.1 to 0.66 cm at 1 m.
  - Camera calibration, centroid noise and ground slope each change it by < 15%.
  - Gravity-aided PnP (tilt from the IMU) is not sensitive to the board errors. It is
    limited by height x attitude error.
- **Verdict (modelled):** the 50 x 50 mm layout meets about 1 cm and 1-2 deg near touchdown
  if either (a) the drone fuses the IMU's tilt into PnP, or (b) each built board is
  measured once.

**Power and parts (power_budget.py).** Contrast model as in Phase 5. Target: C = 1 at 9.1 m
altitude and 9 m lateral, on the worst ground, with the five LEDs adding.

| Option | Intensity needed | Total LED peak current |
| --- | --- | --- |
| 660 nm, no filter | 26 mW/sr | 77 mA (OSLON Optimal hyper red) |
| 660 nm + 660/30 bandpass | 2.2 mW/sr | ~5 mA |
| 940 nm, no filter | 78 mW/sr | 390-1280 mA |
| 940 nm + 940 bandpass | 3.3 mW/sr | 17-54 mA |

- **Choice: 660 nm hyper red, camera unchanged.** The biggest unknown is the OV9281's visible
  QE (assumed ~0.55 at 660 nm).
- **No separate far emitter is needed.**
- **Radio chip: nRF54L15.**
  - Prototype on a Seeed XIAO nRF54L15; final on a 6 x 6 mm module.
  - ~0.8 mA while lit and ~10-15 uA advertising, against ~12-25 mA and ~1-1.5 mA for ESP32
    parts.
  - While lit the LEDs dominate, so the chip mainly fixes standby time and removes the
    100+ mA radio peaks.
- **Battery:** lit average ~39 mA, peaks ~80-100 mA. That rules out CR2032/CR2450, which are
  rated at a few mA continuous.
  - Varta CoinPower CP1654 A3 (16.1 x 5.4 mm, 120 mAh, ~2C): ~2.5 h lit.
  - LiPo 401020 (~160 mAh): ~3.3 h lit.
  - CR2 for long unattended use.
- **Requirement that sizes the battery:** the user set lit time to under 2 hours per
  deployment, so the battery is the CP1654 A3. That is ~2.5 h modelled, a ~1.25x margin
  before cold and ageing.
- **Not measured:**
  - OV9281 visible QE;
  - real LED intensity per mA at 15 mA;
  - cell ratings (distributor data);
  - XIAO regulator, charger and protection.

## 2026-11-19: verification of PCB v0.3 by four agents: corrections (supersedes parts of the previous entry)

Four agents ran: a model review, a parts check, a power/MCU check and a learning-resources
search. They found errors in the previous entry. The scripts are fixed and re-run. All
results are still **modelled**.

**Model bugs found and fixed:**
1. **The five LEDs were assumed to add up at 9 m.** They are 2-5.5 px apart. Rendering
   gives the brightest pixel 0.28 of one LED's flux (σ = 0.8 px blur), not 5 × 0.4 = 2.0.
   Even the original single-LED ETA of 0.4 was inconsistent with descent_study's σ of 0.8.
2. **The worst case was outside the field of view.** 9 m lateral is 44.5° off nadir; the
   camera sees at most 6.4 m across the width (35°), 7.5 m at the corners.
3. **Attitude error was drawn as a total angle**, about 0.63σ mean. It is now drawn per
   axis, about 2× larger.
4. **The rangefinder ignored the ground slope.** It now hits the sloped ground under the
   drone.
5. **The far stage used a separate far emitter.** It now uses the five-LED cluster
   centroid.
6. **Lateral errors were compared in different frames.** They are now reported relative
   to gravity (world) and relative to the beacon.

**Corrected localization** (`docs/hardware/BEACON_PCB_v0.3.md` §1):
- Relative to gravity, median: 11 cm at 9 m, 1.1 cm at 1 m, 0.34 cm at 0.3 m, 0.14 cm at
  0.15 m (nominal, 0.5° per axis). Pessimistic (1.5° per axis): 29, 3.1, 1.0 and 0.45 cm.
  Below about 1.5 m this is limited by the drone's attitude accuracy.
- Relative to the beacon with a calibrated board: 0.07 [0.14] cm at 0.15 m (pessimistic).
- Yaw p95: ≤ 0.7° nominal; pessimistic 2.4° at 3 m and ≤ 1.4° below 1 m.
- Misidentification: 0%, for clean separated dots only.
- The earlier claim of "about 1 cm below 1-1.5 m" was optimistic by about 2×. Now: about
  1 m nominal, about 0.3 m pessimistic.

**Corrected power** (C = 1 at the edge of the view, worst ground, full sun):

| Setup | Total peak current |
| --- | --- |
| 660 nm, no filter | 394 mA |
| 660 nm with a stock 650 nm IR-cut | 816 mA |
| **660 nm + 660/30 bandpass** | **34 mA** |

The earlier no-filter figure of 77 mA was about 5× too low.

**Parts corrections (agents, from datasheets and distributors):**
- **LED:** OSLON Optimal hyper red is discontinued, and Samsung LH351H is obsolete.
  - Use ams OSRAM OSLON SSL 120 GH CSSPM1.24 (active), or the Cree XP-E2 Photo Red.
- **XIAO nRF54L15 V1.2:**
  - 200 mA fixed charger (SGM40567), 600 mA buck, no battery protection.
  - PWM reportedly only on P1 pins (D0-D5).
  - Pinout change for boards made after August 2026.
- **Varta CP1654 A3:** 60 mA standard charge, and it requires external protection, so it
  cannot be used directly on a XIAO.
  - Use the Adafruit #2750 (350 mAh, protected): about 5.5 h lit at the design point.
- **Camera:** many Arducam OV9281 modules have a 650 nm IR-cut filter, which removes about
  70% of a 660 nm LED. Buy without one.
- No published OV9281 visible QE curve exists for this or related OmniVision sensors.

**Revised design:** 660 nm LEDs at about 20 mA each (68 Ω from 3.3 V), plus a 660/30 nm
bandpass on the camera, gives C ≈ 3 at the edge of the view. BOM: `docs/hardware/BOM_v0.3.md`.

## 2026-11-19: radio chip decision: XIAO ESP32-C6 (user's choice)

**Decision.** The user chose the Seeed XIAO ESP32-C6 (DigiKey 1597-113991254-ND, ~$5.38)
over the XIAO nRF54L15.

**Basis** (comparison table in `docs/hardware/BEACON_PCB_v0.3.md` §3; figures from datasheets and
Seeed's tables; some ESP32 radio figures not verified):
- While lit, the LEDs (~50 mA) dominate, so the lit time is ~3.5-5.3 h for the ESP32-C6
  against ~5.5 h for the nRF54L15. Both exceed the 2 h requirement.
- The nRF54L15's advantage, months of standby with Bluetooth on versus ~4-5 days, is not
  needed when the beacon is switched on shortly before use.
- The ESP32-C6 keeps ESP-IDF, which firmware v3 already uses.

**Consequences:**
- **Charging:** 100 mA onboard charger, fine for the protected 350 mAh cell.
- **LED pins:** D0-D4 = GPIO0, 1, 2, 21, 22. None are strapping pins; GPIO3 is the RF-switch
  supply. Verify against the Seeed schematic.
- **Firmware v3:** needs a port to `esp32c6`. The C6 has 2 RMT TX channels, so one RMT
  channel carries the shared code and LEDC gives per-LED dimming.
- **Without the camera filter** (~60 mA per LED) the lit time falls to ~1.5 h, so the
  660 nm camera bandpass is now required, not optional.

## 2026-12-01: simpler detector and firmware (detector/beacon, device/firmware)

**What changed:**
- **Detector rewritten on standard pieces:** NumPy, OpenCV, PyAV; no PyTorch or GPU.
  - One method, epoch folding plus a matched filter, replaces `stream_detect.py`, `fold_detect.py`
    and the model zoo.
  - Decoys: rate-scaled waves for square waves; random balanced codes, on the same fold, for codes.
  - Size: 5,995 lines in 39 files became 1,404 in 16, including tests.
- **Firmware v3 without Bluetooth:** the image went from 464 KB to 165 KB.

**Checked:**
- **Studies, measured against the old scripts:** `link_budget`, `power_budget`, `pnp_study` and
  `descent_study` give byte-identical output with the same seeds.
- **Detector, modelled, on synthetic swaying clips with 2 DN noise:**
  - a 6 DN LED is found within 1 px with a positive margin over decoys, for sq1, sq12 and mseq63;
  - an empty clip gives no margin.
- **Encoder sweep, modelled, rewritten on synthetic clips.** LED score with a 12 DN LED:
  lossless 75.5; x264 50 Mbps 69.6; 20 Mbps 56.5; 8 Mbps 39.0; 8 Mbps with GOP 37: 33.9; all-intra
  50 Mbps 58.1; MJPEG at 30 Mbps 44.7 and at 43.7 Mbps 62.8. Same trends as 2026-11-18: bitrate
  matters, long GOP beats all-intra at equal bitrate, and MJPEG loses more.

**Not yet re-checked:** the new detector on the real 2026-11-18 clips. That clip is no longer on
the lab PC, so get it from the team before relying on real-footage numbers again.
