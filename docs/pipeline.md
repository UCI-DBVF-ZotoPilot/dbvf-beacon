# The detector pipeline: what each stage does and how to run it

Summary: the beacon blinks in a known rhythm, so the detector looks for pixels whose brightness
changes on that rhythm after the camera's sway is removed. `pipeline/stream_detect.py` does all of
it in one pass; the step-by-step scripts below are the original, slower path and still work.

## How detection works

1. **Register.** Every frame is mapped onto a reference frame: an ORB/RANSAC homography, then a
   DIS dense-flow residual. A fixed point in the scene keeps one coordinate in the reference frame,
   so the camera sway drops out. On the validation clip the point moved across 50 x 116 px in the
   raw frames, and the tracking error was about 0.5 px.
2. **Spatial high-pass** (sigma 4 px, normalized for pixels that leave the view). This keeps
   point-like changes and removes smooth ones (clouds, shading).
3. **Matched filter per pixel** (lock-in detection, on the GPU). For each pixel it fits a
   50%-duty square wave by regression. The phase is unknown, so 50 start phases are tried, and the
   frequency is searched over 0.97-1.03 x the nominal rate. Nuisance regressors are removed: slow
   drift below 0.6 Hz, keyframe impulses, and a GOP sawtooth.
4. **Decoys.** The same search runs at frequencies where no beacon is (0.71, 0.83, 1.21, 1.37 and
   1.53 Hz). Raw z-scores run high, so a candidate is judged by its **margin over the decoy
   z-scores**, its **cycle-to-cycle consistency** and how **compact** it is.

`stream_detect.py` does the same with running sums (correlations with the blink frequency and its
harmonics), so memory does not grow with clip length: ~12 s for a 7.5 s clip, ~75 s for 61 s.

## Files

```
pipeline/
  stream_detect.py  FAST PATH: one-pass streaming GPU detector (decode, register, flow, lock-in, score)
  fold_detect.py    detector for any periodic code (m-sequence, Manchester, Gold), by folding
  codes.py          code waveforms; the firmware reproduces them bit for bit
  core.py           shared: stabilize, nuisance design, templates, matched filter, peaks, GPU memory cap
  fps_check.py      real frame timing from the container timestamps
  decode.py         video -> gray.npy / bgr.npy / t.npy (+ preview PNGs)
  register.py       frame -> reference homographies; sway range and spectrum
  flow_cache.py     dense-flow residual after the homography (parallax, foliage)
  gpu_detect.py     per-pixel square-wave matched filter with decoy frequencies (GPU)
  pixel_probe.py    one-point deep check: frequency scan, folds, per-cycle, local map
  keyframe_test.py  rules out keyframe-locked codec artefacts at a point
  render_confirm.py annotated, sway-tracked confirmation video
  render_track.py   tracked videos of detections
  inject.py         synthetic LEDs in real footage (raw path + codec, or straight into the stack)
  sim_sites.py      sites for synthetic beacons
  features.py       per-candidate features (harmonics, shape, compactness, motion)
  harness.py        ground-truth metrics: Pd vs amplitude, false alarms per Mpx.s, ROC, rank
```

## Step-by-step run

`WORK` is a scratch folder outside the repo; it needs about 10 GB for a 7.5 s 720p clip.

```powershell
$py = ".\.venv\Scripts\python"; $W = "$env:TEMP\beacon-work"; $clip = "C:\path\to\clip.mp4"
& $py -I pipeline\fps_check.py $clip
& $py -I pipeline\decode.py $clip $W
& $py -I pipeline\register.py $W                          # ~1-2 min, CPU
& $py -I pipeline\flow_cache.py $W                        # ~2 min, CPU
& $py -I pipeline\gpu_detect.py $W                        # ~30-50 s, GPU, whole frame
& $py -I pipeline\gpu_detect.py $W --reuse --roi 480 160 640 400
& $py -I pipeline\pixel_probe.py $W 562 320
& $py -I pipeline\keyframe_test.py $W 562 320
& $py -I pipeline\render_confirm.py $W 562 320 0.990 0.76
& $py -I experiments\encoder_sweep.py $W                  # ~5 min
& $py -I experiments\link_budget.py --height-m 9.14
```

- Coordinates are in the reference frame (the middle frame by default).
- **Regression check:** on the validation clip, `gpu_detect.py --roi 480 160 640 400` must rank
  (562, 320) #1 in the R channel.
- `--gop` (gpu_detect.py) and the fifth argument of pixel_probe.py set the recorder's keyframe
  interval in frames.
- `render_confirm.py` rotates the close-up 90 degrees clockwise (a sideways-held phone).

## Machine safety

An over-full GPU silently spills into system RAM and crashed the dev laptop
([history/handover/2026-11-18_pc_crashes.md](history/handover/2026-11-18_pc_crashes.md)).
`pipeline/core.py` caps each process at 70% of GPU memory (`BEACON_GPU_FRAC`). For long runs set
`BEACON_THROTTLE=0.15` and `OMP_NUM_THREADS=4`, and run one heavy job at a time.

## Recording test clips with ProtoCam

From the ProtoCam repo root (lab build). The `encoder_*` extras override the shipped encoder
settings; the take's file name gets a suffix such as `_enc-50M-gopfirst`. Full list of extras:
ProtoCam's README.

```powershell
powershell -ExecutionPolicy Bypass -File tools\run-capture.ps1 -Name led_50M_gopfirst -Flavor lab -Seconds 20 `
  -Extras '--es camera_id 2 --ei high_speed_fps 100 --ei auto_record_seconds 12 --ef encoder_bitrate_mbps 50 --ei encoder_gop_frames -1'
```
