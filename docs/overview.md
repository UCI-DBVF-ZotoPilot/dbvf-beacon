# Project overview: payload localization from a drone camera

A drone (ArduPilot, IMU + RTK GPS) must latch onto a payload: ±2-5 cm lateral, ±2° yaw. A
downward camera finds a beacon on the payload, and the target goes to ArduPilot as MAVLink
`LANDING_TARGET`. Links marked **↗** open another repo. *Measured* = real recordings or hardware;
*modelled* = simulation or datasheets.

```mermaid
flowchart LR
  B["Beacon<br/>5 blinking 660 nm LEDs<br/>(or retro tape lit by the drone)"] --> C
  C["Camera<br/>OV9281: mono, global shutter, no filter<br/>1280x800 MJPEG @ 100 FPS"] --> D
  D["Detector<br/>register, fold, matched filter, decoys"] --> P
  P["Pose<br/>far: bearing x height<br/>near: PnP (yaw)"] --> M
  M["MAVLink LANDING_TARGET<br/>(Jetson Orin Nano)"] --> A["ArduPilot"]
```

## Repositories

| Repo | Concern | Go to |
|---|---|---|
| **dbvf-beacon** (this one) | the beacon link: [detector/](../detector/) (CV) and [device/](../device/) (firmware + PCB) | [README](../README.md) |
| **protocam** | camera stand-in: Android app recording 100 FPS with exact timing | [↗ protocam](https://github.com/UCI-DBVF-ZotoPilot/protocam) |
| **dbvf-studies** | simulation studies that chose the beacon; pose research | [↗ dbvf-studies](https://github.com/UCI-DBVF-ZotoPilot/dbvf-studies) |

## How we got here (2026-11-16 to 11-27)

1. **100 FPS on a phone (measured).** No flight camera yet, so ProtoCam records 100 FPS with
   exact sensor timestamps. A late frame would look like a blink.
   [↗ protocam: how 100 FPS was attained](https://github.com/UCI-DBVF-ZotoPilot/protocam#how-100-fps-was-attained-extraneous-but-extremely-interesting-so-i-figured-id-put-this-in)
2. **First LED clip, timing checked (measured).** A 1 Hz LED far across a field, filmed hand-held:
   747 frames, every gap 10.000 ms. [FINDINGS 11-18](findings/FINDINGS.md#2026-11-18-first-detection-red-led-swayed-phone-daylight)
3. **Removing the sway, then testing every pixel (measured).** A homography maps each frame onto
   the middle frame (valid when the camera only rotates or the scene is flat). DIS optical flow
   then corrects what that misses. Each pixel is then tested for the blink rhythm (lock-in).
   [detector: how it works](../detector/README.md#how-it-works)
4. **Keyframe confound, GPU detector (measured).** The phone's encoder put a keyframe every
   100 frames, the same as the blink rate. We modelled it out, added decoy rates and moved the
   search to the GPU. [FINDINGS 11-18](findings/FINDINGS.md#2026-11-18-first-detection-red-led-swayed-phone-daylight)
5. **Found at ~37 ft (measured, confirmed by the user).** A 2x2 px change invisible in any frame
   ranked #1 in the frame. Later, 7 of 7 night clips were found with 0 false alarms.
   [FINDINGS: night](findings/FINDINGS.md#2026-11-18-night-recordings-nine-clips-one-scene-stream_detectpy-on-full-61-s-clips)
6. **Compression hides blinks (measured on re-encoded footage).** Bitrate matters and colour is
   lost, so detect on brightness. [FINDINGS: encoder sweep](findings/FINDINGS.md#2026-11-18-offline-encoder-sweep-experimentsencoder_sweeppy)
7. **A filter beats LED colour (modelled).** Unfiltered, 74% of the camera's grass signal is
   near-infrared. [FINDINGS: link budget](findings/FINDINGS.md#2026-11-18-daylight-link-budget-ir-vs-visible-experimentslink_budgetpy)
8. **Marker choice (modelled).** LEDs beat printed tags. To keep the camera unfiltered we chose
   660 nm LEDs and code gating. [↗ dbvf-studies: marker report §11](https://github.com/UCI-DBVF-ZotoPilot/dbvf-studies/blob/main/docs/marker_compare_report.md#11-update-2026-11-19-unfiltered-camera)
9. **Passive options and yaw (modelled).** Retro tape works at 1-12 m with a light on the drone; a
   tag in the payload's CAD gives yaw. [↗ dbvf-studies: marker report §12](https://github.com/UCI-DBVF-ZotoPilot/dbvf-studies/blob/main/docs/marker_compare_report.md#12-update-2026-11-19-2-passive-payloads),
   [↗ dbvf-studies: pose research](https://github.com/UCI-DBVF-ZotoPilot/dbvf-studies/blob/main/docs/pose_research_report.md)
10. **Compact PCB and firmware (modelled; firmware built).** A 50 x 50 mm board design and ESP32
    firmware v1 → v3. [device/](../device/README.md)
11. **Next: a real retroreflective-tape sample test.**

## Key decisions

| Decision | Why | Evidence |
|---|---|---|
| Unfiltered camera | It stays usable for tags. A filter doesn't stop sun glints, so the code must reject them anyway. Cost: ~4-8x LED current in sun | [↗ dbvf-studies: §11](https://github.com/UCI-DBVF-ZotoPilot/dbvf-studies/blob/main/docs/marker_compare_report.md#11-update-2026-11-19-unfiltered-camera); [PCB power table](../device/hardware/BEACON_PCB_v0.3.md#2-led-colour-and-camera-filter-660-nm-with-a-660-nm-bandpass-on-the-camera) |
| 660 nm LEDs | Colour barely matters unfiltered; 660 keeps a matching filter as a later option (7-29x contrast) | [↗ dbvf-studies: §11](https://github.com/UCI-DBVF-ZotoPilot/dbvf-studies/blob/main/docs/marker_compare_report.md#11-update-2026-11-19-unfiltered-camera) |
| K = 3 code gating | A glint matches one blink step 1 time in 3, so require 3 in a row: 0.97-1.00 detection, 0 wrong IDs | [↗ dbvf-studies: §11](https://github.com/UCI-DBVF-ZotoPilot/dbvf-studies/blob/main/docs/marker_compare_report.md#11-update-2026-11-19-unfiltered-camera) |
| Lateral = bearing x height | At altitude the beacon is a few pixels, too small for PnP. Direction x rangefinder height is precise. PnP takes over below ~3 m | [↗ dbvf-studies: §5](https://github.com/UCI-DBVF-ZotoPilot/dbvf-studies/blob/main/docs/marker_compare_report.md#5-why-lateral-accuracy-is-a-system-problem-not-a-marker-problem) |
| The system limits accuracy | Drone tilt error and the camera mount give ~8 cm at 9 m (±2 cm only below ~2.3 m). Calibrate before improving the marker | [↗ dbvf-studies: §6](https://github.com/UCI-DBVF-ZotoPilot/dbvf-studies/blob/main/docs/marker_compare_report.md#6-system-error-budget) |
| Tag in the CAD for passive yaw | A flat tag in the payload's end face gives ~1° yaw; a plain cylinder gives none | [↗ dbvf-studies: §12](https://github.com/UCI-DBVF-ZotoPilot/dbvf-studies/blob/main/docs/marker_compare_report.md#12-update-2026-11-19-2-passive-payloads) |

## Glossary

| Term | Meaning |
|---|---|
| Global shutter | All pixels exposed at once, so no motion shear (the OV9281 has one) |
| MJPEG / GOP, keyframe | Per-frame JPEG video / H.264's full frame plus change-only frames; keyframe pulses can mimic a blink |
| Registration, homography | Aligning frames so the ground stays still; a 3x3 map between views of a flat scene |
| Lock-in, matched filter | Correlating each pixel with the known blink so signal adds up and noise averages out |
| Decoy rates | Rates where no beacon is; they show how high noise alone scores |
| Code gating (K) | Trust a spot only after K blink steps in a row match the code |
| Bearing, PnP, IPPE | Direction to the target; pose from known 3-D points; the exact PnP for flat targets |
| AprilTag (tag36h11) | Printed square code giving ID and pose |
| Retroreflection, R_A, observation angle | Tape returning light to its source; how much it returns; source-to-camera angle, which must stay small |
| DN | One step of the sensor's brightness output |

Deeper reading: [LEARNING.md](LEARNING.md) (first principles) and [RESOURCES.md](RESOURCES.md)
(every paper and tool used).
