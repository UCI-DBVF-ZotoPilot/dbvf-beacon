# The journey so far (2026-11-16 to 2026-11-27)

Summary: in about ten days we went from "can a phone record good enough video?" to a working
detector on real footage, a simulation-backed choice of marker, a beacon PCB design and its
firmware. Each step below is one or two plain sentences, with a link to the detail. **Measured**
means it came from real recordings; **modelled** means simulation or datasheets.

Links into the sister repositories open on GitHub.

### 1. Exact 100 FPS capture on the phone (measured)
The flight camera wasn't in hand yet, so we made the phone record 100 frames per second with a true
sensor timestamp on every frame. The method depends on timing, so a frame that arrives late or
twice would look like a blink. ProtoCam's lab build holds exactly 10.000 ms per frame in long takes
with zero drops. *Detail:* [ProtoCam README](https://github.com/UCI-DBVF-ZotoPilot/protocam/blob/main/README.md), [ProtoCam device log](https://github.com/UCI-DBVF-ZotoPilot/protocam/blob/main/docs/experiments.md).

### 2. The first LED clip (2026-11-18), and checking its timing (measured)
A red LED blinking once a second sat on a laptop far across a field while the phone was swayed by
hand. Before trusting anything, we checked the file's timestamps: 747 frames in 7.46 s, 739 of 746
gaps exactly 10.000 ms, no gaps or duplicates. *Detail:*
[FINDINGS 2026-11-18](findings/FINDINGS.md#2026-11-18-first-detection-red-led-swayed-phone-daylight).

### 3. Removing the hand sway, then the per-pixel blink test (measured)
**Registration** warps every frame onto one reference frame so a fixed point on the ground stays on
one pixel (the sway was 50 x 116 px; the residual about 0.5 px). Then **lock-in detection** asks, for
every pixel, "does this brighten and darken on a 1 Hz square wave?", adding up the evidence over
every blink. *Detail:* [pipeline.md](pipeline.md#how-detection-works), [LEARNING.md](LEARNING.md).

### 4. The keyframe confound, and the GPU detector (measured)
The phone's encoder put a full "keyframe" every 100 frames, which is exactly the beacon's 1 Hz
rate, and those size pulses produced false 1-5 Hz hits. We modelled the keyframes as nuisance
signals, added decoy frequencies to measure the honest noise level, and moved the per-pixel search
to the GPU. *Detail:* [FINDINGS 2026-11-18, *Confounds*](findings/FINDINGS.md#2026-11-18-first-detection-red-led-swayed-phone-daylight); [pipeline.md](pipeline.md).

### 5. The detection at ~37 ft, confirmed by the user (measured)
The detector's top candidate, at reference pixel (562, 320), was the LED: the user confirmed it
against a still photo. It was a 2x2 px change of about 12 brightness steps, invisible in any
single frame. From the laptop's apparent size (30.9 px for ~40 cm at f = 873 px) the distance was
about 11.3 m (35-39 ft). Later, 9 night clips gave 7 of 7 detections and 0 false alarms in the 2
empty ones, and a streaming detector cut the run time about 20x. *Detail:* [FINDINGS 2026-11-18](findings/FINDINGS.md#2026-11-18-first-detection-red-led-swayed-phone-daylight),
[night recordings](findings/FINDINGS.md#2026-11-18-night-recordings-nine-clips-one-scene-stream_detectpy-on-full-61-s-clips), [streaming detector](findings/FINDINGS.md#2026-11-18-streaming-gpu-detector-pipelinestream_detectpy).

### 6. The encoder sweep: bitrate matters, and colour is lost (measured on re-encoded footage)
We injected synthetic LEDs into real footage and re-encoded it at many settings. A higher bitrate
and a long GOP keep far more of a faint LED, and the red colour is almost entirely lost (the LED
appeared gray), so the detector works on brightness only. This drove ProtoCam's encoder controls
and CV capture preset. *Detail:*
[FINDINGS encoder sweep](findings/FINDINGS.md#2026-11-18-offline-encoder-sweep-experimentsencoder_sweeppy).

### 7. The daylight link budget: a filter matters more than wavelength (modelled)
For the downward camera at 30 ft we compared LED light against sunlit ground. Without a filter, 74%
of the mono OV9281's grass signal is near-infrared (plants reflect ~48% there), so an IR LED gains
little; a narrow bandpass filter around the LED's colour helps far more than the LED's wavelength.
*Detail:* [FINDINGS link budget](findings/FINDINGS.md#2026-11-18-daylight-link-budget-ir-vs-visible-experimentslink_budgetpy).

### 8. The marker comparison, and the decision to stay unfiltered (modelled)
A physically based simulator (sun, ground plates, optics, noise, MJPEG, sway, glints) compared an
LED constellation against AprilTags. The LEDs won on robustness. Then, to keep the camera unfiltered,
we chose 660 nm LEDs and **code gating** (three correct blink steps before trusting a spot), which
held 97-100% detection among hundreds of glints. *Detail:* marker report [§1](https://github.com/UCI-DBVF-ZotoPilot/dbvf-studies/blob/main/docs/marker_compare_report.md#1-answer-first-updated-2026-11-19-the-camera-stays-unfiltered),
[§11](https://github.com/UCI-DBVF-ZotoPilot/dbvf-studies/blob/main/docs/marker_compare_report.md#11-update-2026-11-19-unfiltered-camera); [overview decisions](overview.md#key-decisions-and-why).

### 9. Passive options, and the pose research (modelled)
**Retroreflective tape** lit from the drone detects at 95-100% from 1 to 12 m, but needs about 10 W
of 850 nm light, diamond-grade tape and 4 cm patches, and fails with the sun almost behind the drone.
A **tag in the payload's CAD** gives ~1° yaw; **markerless** shape fitting can't see yaw on a plain
upright cylinder. The pose research explains why: yaw needs a distinct feature, and its error grows
with height. *Detail:* [marker report §12](https://github.com/UCI-DBVF-ZotoPilot/dbvf-studies/blob/main/docs/marker_compare_report.md#12-update-2026-11-19-2-passive-payloads),
[pose research report](https://github.com/UCI-DBVF-ZotoPilot/dbvf-studies/blob/main/docs/pose_research_report.md).

### 10. The compact PCB beacon and its firmware (modelled; firmware built)
A 50 x 50 mm board with five deep-red LEDs (one raised 15 mm so PnP can resolve yaw) and a XIAO
ESP32-C6 was designed and simulated, not built. Unfiltered in full sun it needs ~80-160 mA per LED.
The ESP32 firmware went from v1 (1 Hz blink with `vTaskDelay`, used for the first clip) to v2
(crystal-timed blink with PWM dimming) to v3 (coded multi-LED blinking in the RMT hardware, with BLE
control). *Detail:* [hardware/BEACON_PCB_v0.3.md](hardware/BEACON_PCB_v0.3.md),
[firmware/esp32_beacon/main/beacon_main.c](../firmware/esp32_beacon/main/beacon_main.c).

### 11. Next: the tape sample test
The next step is a real retroreflective-tape sample under a drone-mounted light, to check the tape
model against measurement: return vs observation angle, tape grade (Type XI vs lower), patch size,
light power, exposure metered on the tape, and behaviour near the anti-solar point. The simulator's
predictions to beat are in [marker report §12](https://github.com/UCI-DBVF-ZotoPilot/dbvf-studies/blob/main/docs/marker_compare_report.md#12-update-2026-11-19-2-passive-payloads).
