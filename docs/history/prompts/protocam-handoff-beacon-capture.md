# Handoff: ProtoCam changes for blinking-beacon capture (from the dbvf_beacon_detect project)

You are working in the ProtoCam Android project (`%USERPROFILE%\AndroidStudioProjects\ProtoCam`).
Read its `README.md`, `CODEX_HANDOFF.md` and `EXPERIMENTS.md` first; they are the ground truth
for ProtoCam itself, and its rules (Play vs lab flavors, no hidden API in Play, DEX audit,
honest loss reporting, no phone screenshots unless `PROTOCAM_ALLOW_SCREENSHOTS=1`) still hold.
This document adds the requirements of a downstream computer-vision project that uses
ProtoCam as its field camera. Read it fully before changing code.

Working rules for this task:
- Show the user every `adb` command you intend to run; never screenshot the phone; never
  read personal files on it. Ask before installing on a device.
- Keep default behaviour unchanged unless an item below says otherwise; add new behaviour
  behind launch extras or a clearly named preset.
- Every change gets unit tests where the logic is pure, and a measured device result in
  `EXPERIMENTS.md` (dated), separating what was measured from what was assumed.
- Report each item's outcome with numbers; if something cannot be done, say what blocks it.

---

## 1. Why: the downstream project in one page

`%USERPROFILE%\projects\dbvf_beacon_detect` (read its `FINDINGS.md`, `docs/LEARNING.md`,
`docs/BEACON_TEMPLATE.md`) detects a small blinking LED beacon in video from a moving
camera. End use: a drone at ~9 m (30 ft) looking down with an Arducam B0332 (OmniVision
OV9281: 1280x800 mono, global shutter, MJPEG 100 fps, 70 deg HFOV) must find a ground pad
with LEDs, descend and localize to ~1 cm. The phone (OnePlus CPH2749, ProtoCam lab build,
camera 2, 100 fps) is the stand-in camera for field tests until the OV9281 is available.

How detection works (so you know what the video must preserve):
1. Every frame is aligned to a reference frame (feature matching + homography + optical
   flow), so each pixel is a fixed ground point over time.
2. Each pixel's brightness time series is correlated with the beacon's known blink code
   (lock-in / matched filter, seconds to a minute of video). The signal can be far below
   visibility in any single frame: a **0.6 DN** blink was detected in a 61 s night clip.
3. A detection counts only if it beats "decoy" frequencies/codes in the same video.

What has been measured that concerns ProtoCam (all in `FINDINGS.md`):
- **Container PTS = sensor timestamps** and are exact (739 of 746 intervals 10.000 ms).
  Keep this; the analysis uses real timestamps, so a dropped frame does not shift timing,
  but it must be *known*.
- **The encoder destroys faint blinking.** Phone-like H.264 at 8 Mbps keeps only ~6-35% of a
  faint LED's brightness step at 1 Hz, and only **~7-8% at 12.3 Hz** (inter-frame coding never
  converges on a step lasting ~4 frames). 50 Mbps keeps ~70-75% at 1 Hz. Intra-only MJPEG
  keeps about the same fraction at every blink rate (~25-40% at high quality, on already-
  compressed footage). All-intra H.264 at 50 Mbps kept only 12%.
- **Colour is lost:** red chroma survives at 0-2% under 4:2:0; detection uses luma only.
- **Keyframes every 1 s** (the default `KEY_I_FRAME_INTERVAL = 1` at 100 fps) inject a 1 Hz
  pulse, exactly at a 1 Hz beacon's rate; it had to be regressed out.
- **Night recordings (2026-11-18, 9 clips, 61 s, shipped encoder ~8 Mbps):** two takes had one
  missing frame each (a 20 ms gap after frame 4678 and 4689); both were GPU-path
  1280x720 -> 1280x800 takes recorded while the phone had radios on. The user reports the
  loss stopped after enabling airplane mode and turning Bluetooth off.
- **File sizes in those takes:** direct 1280x720 ~7.7 Mbps; GPU 1280x800 ~8.1-8.3 Mbps
  (consistent with `recommendedBitRate = w*h*fps/12`, floor 8 Mbps: 8.0 vs 8.5 Mbps). The
  user nevertheless reports the GPU 720->800 path "inflates file size a lot" in other takes;
  that has not been measured here (see item P1-2).
- **Labels go wrong in the field:** 2 of 9 night takes had wrong labels (a mode button press
  misread; a "no beacon" take with the beacon on). Automatic, machine-recorded labels fix this.
- Detection is limited by real-world clutter (wind-blown foliage, edges shimmering under
  imperfect alignment, hand sway, codec keyframes, 120 Hz light flicker aliasing at 100 fps),
  more than by sensor noise. Anything the camera pipeline does *temporally* (denoising,
  stabilization warps, exposure changes, keyframe pulses) adds clutter in exactly the band
  the detector listens to.

The beacon (firmware v3 in `%USERPROFILE%\projects\dbvf_mock_active_ir_beacon`, ESP32,
built but not yet flashed/tested): up to 6 LEDs, each on an RMT channel with hardware-timed
codes (square 1 / 12.3 Hz, shared m-sequence 63 or Manchester(m-seq 31) at 25 chips/s, Gold
codes per pad or per LED, steady), per-LED dimming via a 39 kHz carrier, and a BLE GATT
service for control (details in P1-1).

---

## 2. The work, in priority order

### P0-1. A "CV capture" preset (encoder + ISP settings for measurement, not looks)

Goal: one switch (launch extra, e.g. `--es capture_preset cv`, plus a Settings toggle in the
lab build) that configures the whole chain for faithful temporal measurement, and logs what
was actually applied.

Encoder (extend `EncoderSettings` / `VideoRecorder`; public MediaCodec API only):
- High bitrate by default in this preset: target ~0.4-1.0 bits per pixel per frame
  (1280x800 at 100 fps: ~40-80 Mbps), clamped to what the codec accepts; log the negotiated
  value (the "Encoder negotiated" line already exists).
- Long GOP: keyframe only at the start (`encoder_gop_frames -1`) by default in the preset; if a
  periodic keyframe is required, use an interval that is not a multiple or sub-multiple of
  common beacon periods (avoid 100, 50, 25, 8 frames; e.g. 137 or 251 frames).
- No B-frames (already), AVC High or HEVC Main; compare both.
- Quality control: where the device supports them, use `KEY_VIDEO_QP_MAX` / `KEY_VIDEO_QP_I_MAX`
  / `KEY_VIDEO_QP_P_MAX` (Android 12+) to cap QP (e.g. <= 18-22) so faint details are not
  quantized away; try `BITRATE_MODE_CQ` and `KEY_QUALITY` if `EncoderCapabilities` reports
  support. Log what the codec accepted (query the output format and `MediaCodecInfo`).
- Report achieved bitrate per take (bytes x 8 / duration) and keyframe positions
  (`Mp4Verifier` can list sync samples) in the take's sidecar (P0-4).

Camera request (CaptureRequest; public keys):
- `NOISE_REDUCTION_MODE_OFF`, `EDGE_MODE_OFF`, `HOT_PIXEL_MODE_OFF` or FAST (log which),
  `SHADING_MODE` FAST or OFF (log), `TONEMAP_MODE_CONTRAST_CURVE` with a linear curve or
  `GAMMA_VALUE` 1.0 if supported (log; otherwise leave default and log it).
  Temporal noise reduction in the ISP smears a blinking point across frames; spatial
  sharpening changes blob shape.
- Stabilization off: `CONTROL_VIDEO_STABILIZATION_MODE_OFF`,
  `LENS_OPTICAL_STABILIZATION_MODE_OFF` where controllable (OIS physically moves the image;
  EIS warps frames). Log the effective values from `CaptureResult`.
- Fixed exposure, ISO, white balance and focus for the whole take (manual exposure and ISO
  already work on the lab 100 fps path): no AE/AWB/AF changes mid-take, because a global
  brightness step is a broadband disturbance. Expose `--el exposure_ns`, `--ei iso`,
  `--ef focus_diopters` (or reuse existing extras) and log per-frame results.
- Optional mono output on the GPU path (`output_effect mono` exists) for OV9281-like takes:
  removing chroma also frees encoder bits for luma.

Acceptance: a 60 s take in the preset reports negotiated bitrate within 10% of the file's
measured bitrate, keyframe only at frame 0 (or at the chosen non-commensurate interval),
NR/edge/stabilization off in every frame's capture result, constant exposure/ISO/focus, and
`LOST 0` in airplane mode.

### P0-2. Lost frames: separate the causes, then fix the GPU-path drops

There are two independent mechanisms; the fix depends on which one fired:
1. **Sensor/HAL skips** (documented in ProtoCam: single slots vanish on calibrated rates,
   on a 1.28 s lattice, triggered by the cellular modem; airplane mode removes them). Not
   app-fixable; the app should *advise* airplane mode and record whether it was on.
2. **GPU-stage drops** on the GPU path (`gpu/GlTransformPipeline`): the camera delivered the
   frame, but the one-slot `SurfaceTexture` hand-off was overwritten before the GPU thread
   consumed it (measured 0-2 per 3,000 frames; GPU frame-time maxima 22-28 ms vs a 10 ms
   budget, isolated spikes).

Tasks:
- Per take, record drop provenance: for every missing slot, whether the sensor frame
  number skipped (HAL) or the frame arrived but was not encoded (GPU), with frame index and
  timestamp, in the sidecar and a `drops.csv` (same idea as `RawSequenceRecorder`).
- Reproduce the user's case: 1280x720 source -> 1280x800 output (the OV9281 geometry
  emulation), 100 fps, 60 s, A/B with airplane mode on/off and direct vs GPU path.
- Reduce GPU-stage drops: profile the frame-time spikes (preview swap every 4th frame,
  `glFinish`, encoder `eglSwapBuffers` blocking); options: drop `glFinish` from the hot path,
  render preview on a separate context/thread or at lower rate, raise GPU-thread priority,
  avoid per-frame allocations, and (bigger change, already noted as future work) an
  encoder-class input via a PRIVATE `ImageReader` + `AHardwareBuffer` import with a deeper
  buffer queue so a single slow frame cannot cause a drop.
Acceptance: 7-minute GPU-path take at 100 fps in airplane mode with 0 GPU-stage drops, and
correct provenance labels in a deliberately stressed run.

### P0-3. Lossless short "ground truth" capture

The downstream analysis needs to know what the scene looked like *before* compression, to
measure codec loss on real LEDs and to emulate any codec (including the OV9281's MJPEG at a
chosen quality) offline. Options, in order of preference:
1. **Y8 burst from the GPU path:** write the GPU stage's mono output (1280x800 x 8 bit =
   1.0 MB/frame, ~100 MB/s at 100 fps) losslessly to storage for 10-30 s, via a PRIVATE/YUV
   readback that does not stall the GPU thread (PBO / `ImageReader` on a second output), with
   the same preallocated-buffer and stream/ring design as `RawSequenceRecorder`. Format:
   `header.json` (size, fps, geometry/emulation profile, exposure, ISO, camera id, crop
   offset), `frames.bin` (concatenated rows) or one file per frame, `frames.csv`
   (index, sensor timestamp ns, frame number, exposure, ISO), `drops.csv`.
2. **RAW10 region of interest:** extend `RawSequenceRecorder` with a crop (e.g. a centred or
   user-placed 640x400 window) so ring mode can hold many seconds instead of a few frames
   at 16-25 MB each.
Acceptance: a 20 s burst with frame count = fps x duration (or every gap listed), readable by
a documented format; state measured sustained write speed and maximum duration.

### P0-4. Sidecar metadata and labels for every take

Every video (and burst) gets a `<take>.json` next to it with:
- device, OS build, app flavor/version, backend, camera id, source size, output size,
  geometry/emulation profile and crop offset, mono on/off, rotation;
- requested and effective fps, guarantee class, measured cadence, `LOST n` with provenance
  (P0-2), airplane-mode state, Bluetooth/Wi-Fi state, thermal status, battery/charging;
- encoder: codec, profile, rate mode, requested and negotiated bitrate, measured bitrate,
  GOP setting and actual keyframe indices, QP limits if set;
- capture: NR/edge/tonemap/stabilization/OIS modes, AE/AWB/AF state, exposure time, ISO,
  focus distance (per take summary; per frame in a CSV);
- **labels**: free-text fields entered in the app before or after a take (beacon on/off,
  mode, distance, height, notes) and, when connected, the beacon state read over BLE (P1-1);
- per-frame CSV: index, sensor timestamp, frame number, exposure, ISO, focus;
- **IMU log** (P1-3).
Acceptance: a Python script can join video frames, per-frame CSV and IMU samples on the
sensor clock; document the clock base (`SENSOR_INFO_TIMESTAMP_SOURCE`, realtime vs unknown).

### P1-1. ESP32 beacon bridge over BLE

Control the beacon from the app and record its state with each take (removes label errors).
Beacon firmware v3 (not yet tested on hardware; coordinate with the user):
- Advertises as **`DBVF-Beacon`**, primary service UUID **`0xFFB0`**.
- Characteristic **`0xFFB1`** (write, UTF-8 text): commands separated by `;`, e.g.
  `mode mseq63; bright 2; mask 11111; rate 25; pad 3; steady 4; steady -1; save`,
  `bright <led> <level>`; modes `off steady sq1 sq12 mseq63 manch31 gold goldper`;
  levels 0-5 (100, 25, 6.25, 1.56, 0.39, 0.10 % duty).
- Characteristic **`0xFFB2`** (read + notify): one text line, e.g.
  `mode=mseq63 rate=25.00 pad=2 mask=111110 steady=-1 levels=000000`.
Tasks (public Android BLE APIs; mind Android 12+ `BLUETOOTH_SCAN`/`BLUETOOTH_CONNECT`
permissions; decide whether this is lab-only):
- Scan/connect, show beacon state in the HUD detail, send presets from a small sheet.
- At record start and stop, read `0xFFB2` and store it, with phone timestamps, in the
  sidecar; subscribe to notifications during the take and log changes with timestamps.
- Optional scripted control via launch extras, e.g. `--es beacon_cmd "mode mseq63; bright 3"`.
- Note: BLE latency (~10-50 ms) is fine for labels; it is not a precise phase sync. A later
  firmware version can add a timing handshake; do not invent one without coordinating.
- Bluetooth radio activity may interact with the camera HAL like the cellular modem does;
  measure `LOST` with the bridge connected vs disconnected (airplane mode, Bluetooth on).

### P1-2. Explain (and fix if real) the GPU-path file-size inflation

Measure, do not assume: same scene, same preset, 60 s, direct 1280x720 vs GPU 1280x720 ->
1280x800 vs GPU 1280x720 -> 1280x720 (forced GPU), colour vs mono. Report requested vs
negotiated vs measured bitrate. Candidate causes to check: the default bitrate formula
scaling with output pixels (8.0 -> 8.5 Mbps expected, ~6%); VBR overshoot; the geometry
stage producing content that is harder to code (resampling, edges of the 720-in-800 frame,
any sharpening); a different rate-control mode on the GPU path; keyframe frequency
differences. Night data point for reference: direct ~7.7 Mbps vs GPU ~8.1-8.3 Mbps.

### P1-3. IMU logging aligned to frames

Log gyroscope and accelerometer (and rotation vector if available) at the highest rate the
device allows, with `SensorEvent.timestamp`, during every take, into the sidecar folder.
Uses: helping frame alignment, measuring hand/drone motion spectra (the detector's clutter
depends on motion frequencies), and later replaying realistic motion in simulation.

### P1-4. Calibration capture helper

A mode/preset for recording a checkerboard calibration video at the same geometry, fixed
focus and exposure as beacon takes (the downstream PnP pose estimation needs lens intrinsics
and distortion of the actual output geometry). Only recording support is needed; calibration
math runs on the PC. Store the geometry/emulation profile in the sidecar so calibration and
beacon takes can be matched.

### P2-1. On-device lock-in preview (later; design only unless P0/P1 are done)

The GPU stage is the natural place for live beacon detection: per pixel, keep running sums
of the aligned brightness multiplied by the code (or fold it into phase bins of the code
period), then display a score overlay. This needs on-device registration (gyro-assisted
homography is a reasonable first step) and float accumulation textures. The PC reference
implementation is `pipeline/stream_detect.py` and `pipeline/fold_detect.py` in the
downstream project. Do not start this before P0 is complete; a short design note is enough.

### P2-2. MJPEG-quality emulation

If cheap: an option to encode JPEG frames at a set quality (to mimic the OV9281's MJPEG). The
downstream project can emulate MJPEG offline from lossless bursts (P0-3), so this is optional.

---

## 3. What to hand back

- A short report per item: what changed, how to use it (launch extras and UI), measured
  results with numbers, and what remains open.
- Updated `README.md` (extras table), `EXPERIMENTS.md` (dated measurements), and the sidecar
  /burst format documented precisely enough to write a reader without reading Kotlin.
- If anything conflicts with ProtoCam's existing rules (Play purity, honest loss reporting,
  no screenshots), the existing rules win; say what was not done and why.
