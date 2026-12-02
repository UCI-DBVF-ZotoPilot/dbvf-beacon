# Project overview: payload localization from a drone camera

Summary: a drone (ArduPilot, with IMU and RTK GPS in its EKF) must position itself over a payload
and latch onto it: ±2-5 cm lateral and ±2° yaw. A downward camera finds a beacon on the payload,
and the computed target goes to ArduPilot as MAVLink `LANDING_TARGET`. This page shows the system,
the repositories, the key decisions and the words you will meet. The story of how we got here is in
[journey.md](journey.md).

## The system

```mermaid
flowchart LR
  B["Beacon on the payload<br/>5 blinking red LEDs (660 nm)<br/>or retro tape lit by the drone"] --> C
  C["Camera<br/>Arducam B0332, OV9281<br/>mono, global shutter, no filter<br/>1280x800 MJPEG @ 100 FPS, 70° HFOV"] --> D
  D["Detector<br/>register frames, lock-in on the blink code,<br/>K = 3 code gating"] --> P
  P["Pose<br/>far: bearing x rangefinder height<br/>near: 5-point PnP (yaw)"] --> M
  M["MAVLink LANDING_TARGET<br/>(Jetson Orin Nano)"] --> A["ArduPilot<br/>precision landing / latch"]
```

Until the OV9281 is in hand, an Android phone running **ProtoCam** records 100 FPS test footage
with exact frame timing. Today the detector runs offline on a PC; the Jetson is the target.

| Stage | Status |
|---|---|
| 100 FPS capture with exact timing | **Measured** on the phone (ProtoCam) |
| Detecting a faint blinking LED in real video | **Measured**: daylight ~37 ft, 7 night clips |
| Choosing the marker; accuracy and robustness | **Modelled** (physically based simulation) |
| Compact 50 x 50 mm beacon PCB | **Modelled** (designed, not built) |
| Beacon firmware | **Built**; codes verified offline against the detector |
| OV9281 camera, Jetson, MAVLink link | **Not started** |

## Repositories

| Repo | Purpose | Main contents |
|---|---|---|
| **[dbvf-beacon](https://github.com/UCI-DBVF-ZotoPilot/dbvf-beacon)** (this one) | Beacon detector, firmware, hardware, project docs | `pipeline/`, `models/`, `experiments/`, `firmware/esp32_beacon/`, `docs/` |
| **[protocam](https://github.com/UCI-DBVF-ZotoPilot/protocam)** | Android 100 FPS recorder, stand-in for the drone camera | lab/play flavours, encoder and ISP controls, RAW10, take sidecars, ADB tools |
| **[dbvf-studies](https://github.com/UCI-DBVF-ZotoPilot/dbvf-studies)** | Simulation studies and research | marker comparison (LEDs, tags, tape, CAD tag, markerless), LED optics bench, pose research report |

Data (clips, caches) never goes in git; see the README's *Data* table.

## Key decisions and why

| Decision | Why | Evidence |
|---|---|---|
| **Keep the camera unfiltered** | The camera stays usable for tags and general vision. A filter does not remove sun glints (they are sunlight too), so glints must be rejected by the code anyway. Cost: the LEDs need ~4-8x more current in full sun, so a 660 nm filter stays the fallback. | [marker report §11](https://github.com/UCI-DBVF-ZotoPilot/dbvf-studies/blob/main/docs/marker_compare_report.md#11-update-2026-11-19-unfiltered-camera); [PCB v0.3 power table](hardware/BEACON_PCB_v0.3.md#2-led-colour-and-camera-filter-660-nm-with-a-660-nm-bandpass-on-the-camera) (modelled) |
| **660 nm deep-red LEDs** | Unfiltered, 630, 660 and 850 nm perform the same (only the sensor's sensitivity differs; 850 needs 1.6x the power). 660 keeps the option of a 660 nm bandpass later, which gives 7-29x contrast. | [marker report §11](https://github.com/UCI-DBVF-ZotoPilot/dbvf-studies/blob/main/docs/marker_compare_report.md#11-update-2026-11-19-unfiltered-camera) (modelled; OV9281 visible QE is ASSUMED) |
| **K = 3 code gating** | The beacon only switches after 2, 4, 6 or 8 frames and always alternates. A random glint matches one step about 1 time in 3, so three correct steps in a row (≤ 1/27) are required. K = 3 holds 0.97-1.00 detection with 0 wrong IDs among hundreds of glints; K = 2 drops to ~0.47. | [marker report §11](https://github.com/UCI-DBVF-ZotoPilot/dbvf-studies/blob/main/docs/marker_compare_report.md#11-update-2026-11-19-unfiltered-camera) (modelled) |
| **Lateral = bearing x rangefinder height** | At altitude the beacon is a few pixels wide, so full PnP is weak. The direction to the beacon's centroid times the measured height is precise (vision p95 0.24 cm at 9.1 m). PnP takes over for yaw below ~3 m. | marker report [§4](https://github.com/UCI-DBVF-ZotoPilot/dbvf-studies/blob/main/docs/marker_compare_report.md#4-results), [§5](https://github.com/UCI-DBVF-ZotoPilot/dbvf-studies/blob/main/docs/marker_compare_report.md#5-why-lateral-accuracy-is-a-system-problem-not-a-marker-problem), [§6](https://github.com/UCI-DBVF-ZotoPilot/dbvf-studies/blob/main/docs/marker_compare_report.md#6-system-error-budget); [descent study](findings/FINDINGS.md#2026-11-19-beacon-pcb-v03-localization-proof-led-colour-radio-chip-battery-experimentsdescent_studypy-experimentspower_budgetpy) (modelled) |
| **Accuracy is limited by the system, not the vision** | EKF attitude error (~0.2°) and the camera mount dominate: about 8 cm (2σ) at 9.1 m, reaching ±2 cm only below ~2.3 m. The marker is 10-100x more precise than that, so calibration matters more than marker choice. | marker report [§5](https://github.com/UCI-DBVF-ZotoPilot/dbvf-studies/blob/main/docs/marker_compare_report.md#5-why-lateral-accuracy-is-a-system-problem-not-a-marker-problem), [§6](https://github.com/UCI-DBVF-ZotoPilot/dbvf-studies/blob/main/docs/marker_compare_report.md#6-system-error-budget) (modelled budget) |
| **Tag in the payload's CAD for passive yaw** | A flat two-tone tag36h11 in the payload's end face gives ~1° yaw with 0 wrong IDs, to ~9 m for a 30 cm face. A plain upright cylinder has no yaw information, and tags wrapped on curves are unreliable. | [marker report §12](https://github.com/UCI-DBVF-ZotoPilot/dbvf-studies/blob/main/docs/marker_compare_report.md#12-update-2026-11-19-2-passive-payloads); [pose research report](https://github.com/UCI-DBVF-ZotoPilot/dbvf-studies/blob/main/docs/pose_research_report.md) (modelled) |

## Glossary

| Term | Meaning |
|---|---|
| **Global shutter** | Every pixel is exposed at the same instant, so a moving drone gives no "rolling" shear. The OV9281 has one; phones usually don't. |
| **MJPEG** | Video where each frame is compressed on its own as a JPEG. No keyframes, but still lossy for tiny dots. |
| **GOP / keyframe** | In H.264, a *keyframe* is a full picture; the frames between (the *group of pictures*) store only changes. Keyframe size pulses can mimic a blink. |
| **Registration** | Warping each frame onto a reference so that a fixed point on the ground keeps one pixel position, cancelling camera sway. |
| **Homography** | A 3x3 matrix mapping one image of a flat scene to another; the main tool for registration. |
| **Lock-in detection** | Correlating each pixel's brightness with the known blink pattern: signal on the beat adds up, noise averages away (like a lock-in amplifier). |
| **Matched filter** | The optimal detector for a known signal shape in noise; here, the blink waveform per pixel. |
| **Decoy frequencies** | Blink rates where no beacon is; their scores show how high noise alone reaches, giving an honest false-alarm level. |
| **Code gating (K)** | Accepting a candidate only after K consecutive on/off switches match the beacon's code timing. |
| **Bearing** | The direction from the camera to the target, from its pixel position and the lens calibration. |
| **PnP** (Perspective-n-Point) | Solving the camera's position and rotation from n known 3-D points and their pixels. |
| **IPPE** | A fast, exact PnP solution for points on a plane (used for flat tags and the flat LEDs). |
| **AprilTag (tag36h11)** | A printed black-and-white square code with error checking; gives ID and pose. |
| **Retroreflection** | Tape that sends light straight back towards its source (road signs), so a light on the drone makes it glow for the drone's camera only. |
| **R_A** | Retroreflective coefficient: how much light the tape returns per unit of light falling on it (cd per lux per m²). |
| **Observation angle** | Angle between the light source and the camera as seen from the tape; retro return falls off fast as it grows. |
| **Link budget** | Accounting of how much beacon signal reaches a pixel compared with the sunlit ground around it. |
| **DN** | Digital number: one step of the sensor's brightness output. |
| **Measured / modelled** | Measured = from real recordings or hardware. Modelled = from simulation, datasheets or assumptions. Every doc keeps them apart. |
