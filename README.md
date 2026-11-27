# dbvf-beacon: find and localize a payload beacon from a drone camera

**Start here.** A drone has to hover over a payload and latch onto it (±2-5 cm lateral, ±2° yaw).
The payload carries a small blinking beacon, and a downward camera finds it. This repository
holds the beacon detector, the beacon's firmware and hardware design, and the project overview.

**The story in brief** (full version, step by step: [docs/journey.md](docs/journey.md)):
1. A phone app (ProtoCam) was made to record 100 FPS video with exact frame timing, because the
   flight camera wasn't in hand yet.
2. In a hand-held daylight clip, a faint red LED blinking once a second, invisible in any single
   frame, was found at ~37 ft. Removing the camera's sway and testing every pixel for the blink
   rhythm found it, and it ranked #1 in the frame. Night clips confirmed it (7 of 7, no false
   alarms).
3. Along the way we learned that video compression hides faint blinks and that a colour filter
   matters more than the LED's colour.
4. Simulation studies (`dbvf-studies`) then chose the beacon:
   - 660 nm red LEDs with a blink code;
   - an unfiltered camera, with glints rejected by checking the code;
   - passive tape or a CAD tag as options for an unpowered payload.
5. A compact 50 x 50 mm beacon board and its ESP32 firmware followed. The board is designed and
   simulated, not built.
6. Next: a real retroreflective-tape sample test.

- New to the project? Read [docs/overview.md](docs/overview.md) (system, repos, decisions,
  glossary), then [docs/journey.md](docs/journey.md) (how we got here, step by step).
- Dated results, measured vs modelled: [docs/findings/FINDINGS.md](docs/findings/FINDINGS.md).
- Teaching document, from first principles: [docs/LEARNING.md](docs/LEARNING.md).

**Where it fits:** beacon → camera → **detector (here)** → pose → MAVLink `LANDING_TARGET` →
ArduPilot. Sister repos: `protocam` (phone recorder, test footage) and `dbvf-studies`
(simulation studies and research). See the [repo map](docs/overview.md#repositories).

## Quick start

Windows, Python 3.14, NVIDIA GPU for the detector (CPU is enough for most experiments).

```powershell
py -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt
.\.venv\Scripts\python -m pip install torch --index-url https://download.pytorch.org/whl/cu130
```

Detect a blinking beacon in a clip (one pass, any clip length):

```powershell
$env:BEACON_GPU_FRAC = "0.7"     # cap GPU memory: an over-full GPU crashed the laptop
.\.venv\Scripts\python -I pipeline\stream_detect.py C:\path\to\clip.mp4 "$env:TEMP\beacon-stream\clip" --rates 1.0,12.3
```

It prints the top candidates per blink rate with a decoy-calibrated false-alarm rate. A hit is
credible when it beats every decoy. The older step-by-step pipeline (decode, register,
`gpu_detect.py`, probes) is listed in [docs/pipeline.md](docs/pipeline.md).

Build the beacon firmware (ESP-IDF v6.1, ESP32):

```powershell
cd firmware\esp32_beacon
idf.py build          # then: idf.py -p COMx flash   (flashing is done by hand)
```

## Layout

```
pipeline/            detector building blocks; stream_detect.py is the fast path (docs/pipeline.md)
models/              detectors with one interface: baseline, GLS statistic, learned (models/README.md)
experiments/         one-off studies: encoder sweep, link budget, PnP, descent, power, IR vs visible
firmware/esp32_beacon/   ESP-IDF project: v3 coded multi-LED beacon with BLE control
  legacy/              v1 (1 Hz vTaskDelay blink, used for the first clip) and v2 (LEDC), not built
tools/slides/        scripts that drew the slides in docs/figures/slides/
media/INDEX.md       index of rendered videos (the videos themselves stay local)
docs/
  overview.md  journey.md  pipeline.md   start here, the story, how to run each stage
  findings/          FINDINGS.md: the dated lab log
  hardware/          beacon template, PCB v0.3, BOM v0.3, LED layout (JSON, the canonical copy)
  figures/slides/    presentation slides (LED beacon, retro beacon, pipeline)
  LEARNING.md  RESOURCES.md   teaching document; every paper and tool used
  history/           agent prompts and hand-over notes, kept for the record
AGENTS.md            working rules for coding agents (and people)
```

## Status

| Measured on real footage | Only modelled (simulation or datasheets) |
|---|---|
| Frame timing of the phone clips: exactly 100 FPS | Beacon PCB v0.3 brightness, power and battery life |
| Faint 1 Hz LED found at ~37 ft, ranked #1 in the frame | Detection at 30 ft in full sun with glints |
| 7 of 7 night clips found, 0 false alarms in 2 empty clips | Pose and yaw accuracy, the system error budget |
| Encoder damage (bitrate, keyframes, lost colour) | Everything about the OV9281 camera (not yet in hand) |

Firmware v3 builds (ESP-IDF v6.1, re-checked 2026-11-27) and its code generators match
`pipeline/codes.py` bit for bit. FINDINGS does not record it being flashed or its timing measured.

## Next steps

1. Design and test a **retroreflective-tape sample** with a light on the drone (see
   [docs/journey.md](docs/journey.md#11-next-the-tape-sample-test)).
2. Bench test with the real OV9281 camera: LEDs, an optional 660 nm filter, tape, 10-40 ft in sun.
3. Build one PCB v0.3 beacon; port firmware v3 to the XIAO ESP32-C6.
4. Run the detector on the Jetson Orin Nano with a live camera feed; send `LANDING_TARGET`.

## Data (never in git)

| What | Where |
|---|---|
| Validation clip (daylight, 37 ft) | `%USERPROFILE%\Downloads\ProtoCam_20261118_160911_478_src1280x720_out1280x720_100fps.mp4` on the lab PC |
| Night clips (2026-11-18) and rendered videos | `media/real/`, `media/sim/` (local, indexed in `media/INDEX.md`) |
| Decoded stacks, flow, caches (multi-GB `.npy`) | `%TEMP%\beacon-*`, regenerated by the pipeline |

Ask the project lead for a copy of the clips.
