# Media index

Videos rendered from this project, for demos. Not in git (`*.mp4` is ignored); keep this
folder backed up. Every tracked video has the same layout: the raw frame with a box that
follows the beacon (red = predicted ON, gray = OFF), stabilized zoomed crops, a live
brightness trace against the predicted waveform (red), and a phase-folded average that
builds up over the clip (red bars = predicted ON).

Render tool: `pipeline/render_track.py` (real clips), `experiments/render_sim_trials.py`
(mock trials). Findings behind each clip: `docs/findings/FINDINGS.md`.

## Real footage: night recordings 2026-11-18 (phone, 100 fps, ~8 Mbps H.264)

| File | What it shows | Key numbers |
| --- | --- | --- |
| `real/night_2026-11-18/HIGH_SLOW_BLINK_CALM_0s.mp4` | bright beacon, 1 Hz, 0-10 s | 76 DN step, OLS z 380 over 61 s |
| `real/night_2026-11-18/HIGH_SLOW_BLINK_TURBULANT_15s.mp4` | heavy hand motion, 15-25 s; beacon leaves the frame at ~20 s | z 267 |
| `real/night_2026-11-18/DIM_SLOW_BLINK_CALM_20s.mp4` | dim beacon, 1 Hz | 4.7 DN step, z 133 |
| `real/night_2026-11-18/DIM_FAST_BLINK_CALM_20s.mp4` | dim beacon, 12.3 Hz: invisible per frame, emerges in the fold | 0.6 DN step, z 16 |
| `real/night_2026-11-18/HIGH_FAST_BLINK_CALM_20s.mp4` | take labelled HIGH_FAST that actually blinks at 1 Hz, dim | 5.7 DN, z 79.5 |
| `real/night_2026-11-18/NONE_TURBULANT_20s.mp4` | take labelled NONE where the beacon was on | 2.9 DN, z 46.5 |

## Simulation: coded beacons injected into a real beacon-free night clip (NONE_CALM)

Synthetic LEDs follow the clip's measured camera motion; 5 ms exposure, 8 ms rolling
readout; then re-encoded with the named codec. "faintest rank 1" = the dimmest injected
beacon that was still the #1 hit in the whole frame.

| File | What it shows | Codec | Detection |
| --- | --- | --- | --- |
| `sim/code_study_x264/square_1Hz_4DN_faintest_rank1.mp4` | square 1 Hz, 4 DN injected (faintest rank1) | x264 | z 35.2, whole-frame rank 1 |
| `sim/code_study_x264/square_1Hz_8DN_brightest.mp4` | square 1 Hz, 8 DN injected (brightest) | x264 | z 57.5, whole-frame rank 1 |
| `sim/code_study_x264/square_12.3Hz_2DN_faintest_rank1.mp4` | square 12.3 Hz, 2 DN injected (faintest rank1) | x264 | z 5.2, whole-frame rank 1 |
| `sim/code_study_x264/square_12.3Hz_8DN_brightest.mp4` | square 12.3 Hz, 8 DN injected (brightest) | x264 | z 49.2, whole-frame rank 1 |
| `sim/code_study_x264/mseq63_25cps_4DN_faintest_rank1.mp4` | m-seq 63 @25/s, 4 DN injected (faintest rank1) | x264 | z 21.5, whole-frame rank 1 |
| `sim/code_study_x264/mseq63_25cps_8DN_brightest.mp4` | m-seq 63 @25/s, 8 DN injected (brightest) | x264 | z 37.9, whole-frame rank 1 |
| `sim/code_study_x264/manch_mseq31_25cps_4DN_faintest_rank1.mp4` | Manchester m-seq 31 @25/s, 4 DN injected (faintest rank1) | x264 | z 16.0, whole-frame rank 1 |
| `sim/code_study_x264/manch_mseq31_25cps_8DN_brightest.mp4` | Manchester m-seq 31 @25/s, 8 DN injected (brightest) | x264 | z 29.4, whole-frame rank 1 |
| `sim/code_study_x264/gold4_constellation_4DN_faintest_rank1.mp4` | 4 LEDs, 4 Gold codes, 4 DN injected (faintest rank1) | x264 | z 17.2, whole-frame rank 1 |
| `sim/code_study_x264/gold4_constellation_8DN_brightest.mp4` | 4 LEDs, 4 Gold codes, 8 DN injected (brightest) | x264 | z 30.6, whole-frame rank 1 |
| `sim/code_study_x264/shared4_constellation_1DN_faintest_rank1.mp4` | 4 LEDs, shared code, 1 DN injected (faintest rank1) | x264 | z 13.0, whole-frame rank 1 |
| `sim/code_study_x264/shared4_constellation_8DN_brightest.mp4` | 4 LEDs, shared code, 8 DN injected (brightest) | x264 | z 64.0, whole-frame rank 1 |
| `sim/code_study_mjpeg-q3/square_1Hz_4DN_faintest_rank1.mp4` | square 1 Hz, 4 DN injected (faintest rank1) | mjpeg-q3 | z 31.0, whole-frame rank 1 |
| `sim/code_study_mjpeg-q3/square_12.3Hz_1DN_faintest_rank1.mp4` | square 12.3 Hz, 1 DN injected (faintest rank1) | mjpeg-q3 | z 9.7, whole-frame rank 1 |
| `sim/code_study_mjpeg-q3/square_12.3Hz_4DN_brightest.mp4` | square 12.3 Hz, 4 DN injected (brightest) | mjpeg-q3 | z 39.1, whole-frame rank 1 |
| `sim/code_study_mjpeg-q3/mseq63_25cps_1DN_faintest_rank1.mp4` | m-seq 63 @25/s, 1 DN injected (faintest rank1) | mjpeg-q3 | z 9.6, whole-frame rank 1 |
| `sim/code_study_mjpeg-q3/mseq63_25cps_4DN_brightest.mp4` | m-seq 63 @25/s, 4 DN injected (brightest) | mjpeg-q3 | z 36.0, whole-frame rank 1 |
| `sim/code_study_mjpeg-q3/manch_mseq31_25cps_1DN_faintest_rank1.mp4` | Manchester m-seq 31 @25/s, 1 DN injected (faintest rank1) | mjpeg-q3 | z 9.1, whole-frame rank 1 |
| `sim/code_study_mjpeg-q3/manch_mseq31_25cps_4DN_brightest.mp4` | Manchester m-seq 31 @25/s, 4 DN injected (brightest) | mjpeg-q3 | z 31.8, whole-frame rank 1 |
| `sim/code_study_mjpeg-q3/gold4_constellation_2DN_faintest_rank1.mp4` | 4 LEDs, 4 Gold codes, 2 DN injected (faintest rank1) | mjpeg-q3 | z 11.9, whole-frame rank 1 |
| `sim/code_study_mjpeg-q3/gold4_constellation_4DN_brightest.mp4` | 4 LEDs, 4 Gold codes, 4 DN injected (brightest) | mjpeg-q3 | z 23.8, whole-frame rank 1 |
| `sim/code_study_mjpeg-q3/shared4_constellation_1DN_faintest_rank1.mp4` | 4 LEDs, shared code, 1 DN injected (faintest rank1) | mjpeg-q3 | z 20.1, whole-frame rank 1 |
| `sim/code_study_mjpeg-q3/shared4_constellation_4DN_brightest.mp4` | 4 LEDs, shared code, 4 DN injected (brightest) | mjpeg-q3 | z 57.0, whole-frame rank 1 |
| `sim/code_study_mjpeg-q3/square_1Hz_4DN_faintest_rank1_40s.mp4` | square 1 Hz, 4 DN injected (faintest rank1, 40 s segment) | mjpeg-q3 | z 31.0, whole-frame rank 1 |
| `sim/code_study_mjpeg-q3/square_12.3Hz_1DN_faintest_rank1_40s.mp4` | square 12.3 Hz, 1 DN injected (faintest rank1, 40 s segment) | mjpeg-q3 | z 9.7, whole-frame rank 1 |
| `sim/code_study_mjpeg-q3/mseq63_25cps_1DN_faintest_rank1_40s.mp4` | m-seq 63 @25/s, 1 DN injected (faintest rank1, 40 s segment) | mjpeg-q3 | z 9.6, whole-frame rank 1 |
| `sim/code_study_mjpeg-q3/manch_mseq31_25cps_1DN_faintest_rank1_40s.mp4` | Manchester m-seq 31 @25/s, 1 DN injected (faintest rank1, 40 s segment) | mjpeg-q3 | z 9.1, whole-frame rank 1 |
| `sim/code_study_mjpeg-q3/gold4_constellation_2DN_faintest_rank1_40s.mp4` | 4 LEDs, 4 Gold codes, 2 DN injected (faintest rank1, 40 s segment) | mjpeg-q3 | z 11.9, whole-frame rank 1 |
| `sim/code_study_mjpeg-q3/shared4_constellation_1DN_faintest_rank1_40s.mp4` | 4 LEDs, shared code, 1 DN injected (faintest rank1, 40 s segment) | mjpeg-q3 | z 20.1, whole-frame rank 1 |
