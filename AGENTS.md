# AGENTS.md: working rules for this repository

This project detects small blinking beacon LEDs in video from a moving camera, for a drone
that must find, approach and precisely localize a ground payload. Read `README.md` (how
to run), `docs/overview.md` (system, repos, decisions), `docs/findings/FINDINGS.md` (dated
results: the ground truth of what has been measured) and `docs/LEARNING.md` (first-principles
guide) before changing anything.

## Repository map

Two concerns, kept apart. Run detector code from `detector/`; build firmware from its folder.

- `detector/` (Python CV, installable package; `pip install -e ".[test]"`):
  - `beacon/`: `video`, `register`, `fold`, `detect` (the pipeline in data-flow order), `codes`
    (the firmware's waveforms), `synth` (synthetic test clips), `optics` and `camera` (shared models).
  - `studies/`: the five studies the docs cite.
  - `tests/`: pytest on synthetic clips. Keep them passing.
- Prefer standard pieces (OpenCV, NumPy, SciPy, PyAV, Mitsuba) over new machinery, and keep one
  implementation of each idea.
- `device/` (beacon):
  - `firmware/esp32_beacon/`: ESP-IDF v3 in `main/`; v1 and v2 in `legacy/`.
  - `hardware/`: PCB v0.3, BOM, template, and `beacon_layout_v0.2.json` (the canonical LED layout).
- `docs/`:
  - `overview.md`: the project start page.
  - `findings/FINDINGS.md`: dated log.
  - `LEARNING.md` and `RESOURCES.md`.
  - `figures/slides/`, with their scripts in `src/`.
  - `history/`: old prompts and hand-overs.
- Sister repos: `protocam` (phone recorder) and `dbvf-studies` (simulation studies). Label links
  into them `↗ repo: ...`.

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
4. **Videos and footage** never go in git (they can show people and places). Keep them local.
5. **Machine safety (Windows laptop).** The detector runs on the CPU and streams frames. Run one
   heavy job at a time, in the background, and never load a whole clip into memory (a past GPU
   pipeline exhausted RAM and crashed the machine; see `docs/history/handover/`).
6. **Scratch output** goes outside the repo (`%TEMP%`). Check free disk space first.
7. **Untrusted inputs.** Run Python that reads downloaded files with `-I`.
8. **Hardware and phone.** Do not buy, send or flash anything without the user's go-ahead.
   For the phone: show every `adb` command to the user, never screenshot the phone, never
   read personal files. Firmware lives in `device/firmware/esp32_beacon` (ESP-IDF v6.1); the
   user flashes it.
9. **Code placement.** Library code in `detector/beacon/`, studies in `detector/studies/`, tests in
   `detector/tests/`, firmware and PCB in `device/`. No loose `.md` at the repo root except
   `README.md` and this file; documents go in `docs/`.

## Environment

Windows 11, Git Bash or PowerShell, Python 3.14 via `py`, venv in `detector/.venv`
(`pip install -e ".[test]"`): NumPy, SciPy, OpenCV, PyAV, pytest. ESP-IDF v6.1 for the firmware.
