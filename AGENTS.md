# AGENTS.md: working rules for this repository

This project detects small blinking beacon LEDs in video from a moving camera, for a drone
that must find, approach and precisely localize a ground payload. Read `README.md` (how
to run), `docs/overview.md` (system, repos, decisions), `docs/findings/FINDINGS.md` (dated
results: the ground truth of what has been measured) and `docs/LEARNING.md` (first-principles
guide) before changing anything.

## Repository map

- `pipeline/`: detection building blocks. The current fast path is
  `stream_detect.py` (one-pass streaming GPU detector); `fold_detect.py` (any periodic
  code); `codes.py` (square/Manchester/m-sequence/Gold waveforms); `inject.py` and
  `sim_sites.py` (synthetic beacons in real footage); `render_track.py` (tracked videos).
  Older scripts (`decode.py`, `register.py`, `flow_cache.py`, `gpu_detect.py`, ...) must
  keep working.
- `models/`: detectors with one interface (`baseline.py`, `stat_detector.py`,
  `learned.py`, `train_learned.py`, `registry.py`); see `models/README.md`.
- `experiments/`: one-off studies (diagnosis, harness, simulation, PnP, IR-vs-visible).
- `firmware/esp32_beacon/`: ESP-IDF beacon firmware (v3 in `main/`, v1 and v2 in `legacy/`).
- `docs/`: `overview.md`, `journey.md`, `pipeline.md`; `findings/FINDINGS.md` (dated log);
  `LEARNING.md` (teaching document) and `RESOURCES.md` (every resource used, plus the broad
  process followed); `hardware/` (beacon template, PCB v0.3, BOM v0.3, layout JSON);
  `figures/`; `history/` (agent prompts and hand-over notes, kept for the record).
- Sister repos: `protocam` (phone recorder) and `dbvf-studies` (simulation studies, research).
- `media/`: every rendered video, indexed in `media/INDEX.md` (videos are gitignored).

## Standing rules

1. **Results discipline.** Record each finished study as a dated entry in `docs/findings/FINDINGS.md`.
   Separate what was measured from what was modelled; give numbers with their
   uncertainty; report negative results honestly.
2. **Held-out truth.** Real beacon recordings are test data. Never train, tune or set
   thresholds on them. If a real positive is used diagnostically, say so in FINDINGS.
3. **Learning log (required).** Keep `docs/LEARNING.md` and `docs/RESOURCES.md` current:
   - `RESOURCES.md`: every paper, documentation page, repository, dataset and tool used,
     with one line on what it was used for; plus the broad process (phases and methods),
     written so a newcomer can follow it. No private chain of reasoning, just the method.
   - `LEARNING.md`: clean human English that teaches the project from first principles
     and foundational paradigms (signal detection, cameras and codecs, registration,
     statistics of false alarms, coding theory, pose estimation), how the pipeline grew
     from the first detection to now, and how to recreate it. Cite references inline so
     the reader can follow along. Teach principles, not the assistant's personal reasoning.
   - Refresh both at major milestones and **before context compaction** (if context
     usage cannot be measured, refresh when a long session has accumulated new results,
     or immediately when the user sends a "recollect" signal).
4. **Videos.** Every rendered video (real or simulated) goes to `media/real/<session>/` or
   `media/sim/<study>/`, with a line in `media/INDEX.md`, and is shown to the user.
5. **Machine safety (Windows laptop, RTX 5080 16 GB).** An over-full GPU silently spills
   into system RAM and crashed the machine. `pipeline/core.py` caps GPU memory per
   process (`BEACON_GPU_FRAC`, default 0.7). For long jobs also set `BEACON_THROTTLE`
   (e.g. 0.05-0.15) and `OMP_NUM_THREADS=4`, run one heavy job at a time, run it in the
   background, and watch it with a watchdog (kill on RAM < 6 GB, GPU memory > 13 GB or GPU
   >= 83 C). Never materialize a float32 copy of a whole video stack.
6. **Caches** (decoded frames, stacks, flow) live outside the repo (`%TEMP%\beacon-*`);
   regenerate them with the pipeline. Check free disk space first.
7. **Untrusted inputs.** Run Python that reads downloaded files with `-I`.
8. **Hardware and phone.** Do not buy, send or flash anything without the user's go-ahead.
   For the phone: show every `adb` command to the user, never screenshot the phone, never
   read personal files. Firmware lives in `firmware/esp32_beacon` (ESP-IDF v6.1); the
   user flashes it.
9. **Code placement.** Detection code in `pipeline/`, trained/tuned detectors in
   `models/`, studies in `experiments/`, firmware in `firmware/`. No loose `.md` at the repo
   root except `README.md` and this file; documents go in `docs/`.

## Environment

Windows 11, Git Bash or PowerShell, Python 3.14 via `py`, venv in `.venv` (torch from the
cu130 index), OpenCV, PyAV, scikit-learn. GPU: RTX 5080 Laptop 16 GB.
