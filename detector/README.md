# detector: find a blinking beacon in shaky video

Offline computer vision on a PC with an NVIDIA GPU. The Jetson Orin Nano is the eventual target.
Part of [dbvf-beacon](../README.md); the beacon it looks for is in [../device](../device/).

## How it works

1. **Register:** warp every frame onto one reference so a ground point stays on one pixel. A
   homography handles flat scenes or a rotating camera; DIS optical flow fixes what remains.
2. **High-pass:** subtract a blurred copy so only point-like changes remain.
3. **Lock-in:** for each pixel, fit the beacon's on/off blink pattern and sum the evidence over
   every blink.
4. **Decoys:** run the same test at rates where no beacon is. A hit counts only if it beats all
   of them.

## Run

```powershell
cd detector
py -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt
.\.venv\Scripts\python -m pip install torch --index-url https://download.pytorch.org/whl/cu130
$env:BEACON_GPU_FRAC = "0.7"   # caps GPU memory: an over-full GPU crashed the dev laptop
.\.venv\Scripts\python -I pipeline\stream_detect.py C:\path\to\clip.mp4 "$env:TEMP\beacon-stream\clip" --rates 1.0,12.3
```

`stream_detect.py` is the one-pass fast path. The older step-by-step scripts (`decode.py`,
`register.py`, `flow_cache.py`, `gpu_detect.py`, `pixel_probe.py`) still work. Regression check
on the 2026-11-18 daylight clip: `gpu_detect.py WORK --roi 480 160 640 400` must rank
(562, 320) #1 in the R channel.

## Layout

```
pipeline/     detection steps; stream_detect.py is the fast path, core.py the shared maths
models/       detectors behind one interface (baseline, GLS statistic, learned); see models/README.md
experiments/  one-off studies: encoder sweep, link budget, PnP, descent, power, IR vs visible
media/        INDEX.md lists rendered videos (the videos stay local, never in git)
```

**Status:** a faint 1 Hz LED was found at ~37 ft (daylight), plus 7 of 7 night clips, all on
real footage. Everything about the OV9281 camera is still modelled.
Results: [../docs/findings/FINDINGS.md](../docs/findings/FINDINGS.md).

**Data:** clips and multi-GB caches (`%TEMP%\beacon-*`) never go in git. Ask the team for the clips.
