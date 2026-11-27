# Prompt: reconcile, document and clean every DBVF repository, then prepare the team push

You are organising a multi-repository student research project so that the team can pick it
up from GitHub and follow it. Work in three passes. **Stop at the checkpoints marked ⛔** and
wait for the user's answer.

## The project in one paragraph

A drone (ArduPilot, IMU and RTK GPS in the EKF) must position itself over a payload and latch
onto it: ±2-5 cm lateral, ±2° yaw. The payload carries a beacon that a downward camera
localizes. The flight camera is an Arducam B0332 (OV9281: mono, global shutter, no IR-cut
filter, MJPEG at 100 FPS, 70° HFOV) on a Jetson Orin Nano. The target is sent to ArduPilot as
MAVLink `LANDING_TARGET`. Until that camera is in hand, an Android phone app (ProtoCam)
records 100 FPS test footage.

So far:
- an offline GPU pipeline found a faint 1 Hz LED at ~37 ft in hand-held footage;
- synthetic studies compared active LEDs, AprilTags, retroreflective tape lit from the drone,
  a tag built into the payload's CAD, and markerless CAD fitting;
- a compact 50 x 50 mm beacon PCB was designed (modelled only);
- ESP32 firmware blinks the beacon.

**Next:** design and test a retroreflective-tape sample. This cleanup comes first.

## Known locations (verify each; there may be more)

| Path | What it is | Git state (as last seen) |
|---|---|---|
| `%USERPROFILE%\AndroidStudioProjects\ProtoCam` | Android 100 FPS recorder: lab/play flavours, calibrated camera-2 path, GPU transform and OV9281 emulation work, `encoder_*` launch extras, ADB tooling (`tools/`), `EXPERIMENTS.md` | Git, `main`. **Uncommitted:** `EncoderSettings.kt`, its unit test, wiring edits, and an `EXPERIMENTS.md` section. Root holds many agent-prompt and report `.md` files, plus `reports/` and `research_notes/`. `snapshots/` and `test-logs/` are gitignored and must stay out. |
| `%USERPROFILE%\projects\dbvf_beacon_detect` | Beacon detection: `pipeline/` (offline GPU detector, `stream_detect.py`), `experiments/` (encoder sweep, link budget, PnP, descent and power studies), `FINDINGS.md` (dated log), `docs/` (beacon template, PCB v0.3, BOM, resources), `prompts/`, `AGENTS.md`. The user says the **test firmware running on the ESP32** is here too (firmware v3 / ESP32-C6 / BLE bridge; locate it). | Git initialised; commits unknown. Another agent worked here, so read `AGENTS.md` and recent files first. |
| `%USERPROFILE%\projects\dbvf_mock_active_ir_beacon` | ESP-IDF v1 firmware: GPIO 32, 1 Hz blink, `vTaskDelay`, with `build/`, `sdkconfig` and `sdkconfig.old` | **Not a git repo.** |
| `%USERPROFILE%\projects\dbvf_marker_compare` | Synthetic study: LED constellation vs AprilTag vs tape vs CAD tag vs markerless; renderer in `mc/`, `experiments/`, `REPORT.md`, `figs/`, `results/` | Git, 3 signed commits. **Uncommitted:** a half-finished 50 mm PCB render test (`experiments/beacon.py`, `analyze_beacon.py`, `diagram_beacon.py`, figs 14-16, edits to `mc/gating.py` and `mc/radiometry.py`), plus `PRESENTATION_BRIEF.md` and `WEEKLY_SUMMARY.md`. |
| `%USERPROFILE%\projects\dbvf_pose_research` | Literature report on 6-DoF pose from a known 3D model, cylinder yaw, roadmap; `REPORT.md` with 52 references | Git init, nothing committed. |
| `%USERPROFILE%\AppData\Local\Temp\claude\2181a7ec59fffac7\342d8faf-359f-4cb2-91f8-a239b8526d4b\scratchpad\visuals\` | Presentation slides (LED beacon, retro beacon, pipeline overview: PNG + SVG + the generating scripts) | **Temporary folder.** Rescue these into the right repo's docs. |
| A "shared notes" or handover folder that other agents mention | Handover notes | Find it (search `%USERPROFILE%\projects` and the repos for "hand-over"/"handover"). Read it, and fold anything useful into docs. |

**Data, which stays out of git** (document where it lives): the validation clip
`%USERPROFILE%\Downloads\ProtoCam_20261118_160911_478_src1280x720_out1280x720_100fps.mp4`, any
night clips, and the multi-GB `.npy` caches under `%TEMP%`.

**Never commit or copy into a repo:** `%USERPROFILE%\.claude\...` (agent memory),
`local.properties`, keystores, tokens, phone logs (`test-logs`), or personal data.

## Pass 1: reconcile the locations and make each one a proper git repository

1. **Inventory.** For each location: purpose, git state (branch, remotes, uncommitted and
   untracked files, large files), and which files belong to which concern. Cover the Android
   recorder, the detection pipeline, the simulation studies, the research, the firmware,
   hardware docs, presentation assets, and agent prompts and history.
2. **Propose a repository map ⛔.** Which repos the team should get, each with a one-line
   purpose; which files move between them; what is archived. Fewer, clearly separated repos
   beat many overlapping ones. Points to decide and justify:
   - whether firmware v1 and v3 belong in one firmware repo or folder, or inside the beacon
     repo;
   - whether `dbvf_marker_compare` and `dbvf_pose_research` stay separate or become `studies/`
     and `docs/research/` inside the beacon repo;
   - where one "start here" overview of the whole project lives.

   Show the map as a table plus a tree, and **wait for approval.**
3. After approval:
   - Make each repo a git repo if it isn't one.
   - Move files between repos with history where practical (`git mv` within a repo; for
     cross-repo moves, a plain copy plus a note is fine).
   - Add solid `.gitignore` files: build outputs, `sdkconfig.old`, ESP-IDF `build/`, `.venv`,
     caches, `*.npy`, clips.
   - Commit the pending work that belongs in each repo as its own clear commits, for example
     ProtoCam's encoder overrides. **Ask first if a commit would include something you're
     unsure about.**
   - Respect existing commit-signing settings and never bypass hooks.

## Pass 2: document what everything does, briefly

For each repo, write or replace the `README.md`:
- what it is and why it exists, in two or three sentences;
- where it fits in the whole system (one line plus a link to the overview);
- quick start: setup and the one or two commands that matter;
- layout: a short annotated tree;
- status: what is measured and what is only modelled;
- next steps.

**The overview ("start here"), in the repo chosen in pass 1:**
- **System diagram:** beacon → camera → detector → pose → MAVLink → ArduPilot.
- **Repo map.**
- **The journey so far,** told in steps the team can follow. A newcomer may have no CV
  background, so each step gets one or two plain sentences and a link to the detail:
  1. ProtoCam's exact 100 FPS capture on the phone.
  2. The first LED clip (2026-11-18), and checking that its frame timing was genuine.
  3. Removing the hand sway (registration) and the per-pixel blink test (lock-in).
  4. The encoder keyframe confound, and the GPU detector.
  5. The user-confirmed detection at ~37 ft.
  6. The encoder sweep: bitrate matters, and colour is lost.
  7. The distance estimate, and the daylight link budget: a filter matters more than
     wavelength.
  8. The marker comparison studies, and the decision to keep the camera unfiltered (660 nm,
     code gating).
  9. Passive options: tape, CAD tag, markerless; and the pose research (yaw on a cylinder).
  10. The compact PCB beacon and its firmware.
  11. Next: the tape sample test.
- **Key decisions and why,** as a short table:
  - unfiltered camera;
  - 660 nm;
  - K = 3 code gating;
  - bearing × rangefinder for lateral position;
  - accuracy is limited by the system, not the vision;
  - tag in the CAD for passive yaw.
- **Glossary** of the 10-15 terms a newcomer will hit: homography, PnP, lock-in, GOP or
  keyframe, MJPEG, global shutter, retroreflection, R_A, observation angle, IPPE, and so on.

**Documentation layout rules:**
- No loose `.md` files at repo roots except `README.md` (and `LICENSE` / `CONTRIBUTING` if
  wanted).
- Everything else goes in `docs/`, with a small, obvious structure, for example:
  - `docs/overview.md`
  - `docs/journey.md`
  - `docs/decisions.md`
  - `docs/findings/` (dated logs)
  - `docs/hardware/`
  - `docs/research/`
  - `docs/figures/`
  - `docs/history/` (agent prompts and handover notes that are worth keeping)
- Prefer merging into fewer good documents over many fragments.
- Keep the big reports (`REPORT.md` files) as-is under `docs/`, linked from the README, and
  write a short summary at the top of each.

## Pass 3: pair the docs with the code, remove the gunk, clean the code

1. **Walk each repo against its new docs.** Every documented script must exist and run. Every
   file must be either documented, clearly supporting, or a candidate for removal.
2. **Remove what doesn't belong** from what gets committed: superseded scripts, one-off
   experiments that were replaced, stale prompts, duplicate reports, scratch outputs, old
   build products.
   - **Don't delete anything from disk.** Move it to
     `%USERPROFILE%\projects\_archive\<repo>\2026-11-27\`, keeping its relative paths, with a
     short `ARCHIVE_INDEX.md` saying what each item was.
   - Use `git rm --cached` or a move for tracked files.
   - Don't rewrite git history unless you find a secret or personal data. If you do, stop and
     tell the user ⛔.
3. **Clean the working code without changing behaviour:**
   - consistent module docstrings saying what the file does and how to run it;
   - comments where the maths or a design choice is non-obvious (registration, matched filter,
     decoys, gating, PnP, radiometry);
   - remove dead code paths and debug leftovers; fix obvious naming;
   - shared constants in one place (camera intrinsics, layout coordinates).
   - Keep it readable over clever. The user plans to reimplement parts from scratch to learn.
4. **Verify before committing:**
   - **ProtoCam:**
     - run Gradle with `JAVA_HOME="%USERPROFILE%\AppData\Local\Programs\Android Studio\jbr"`;
       the shell has no java on PATH;
     - `:app:testLabDebugUnitTest`, `:app:assembleLabDebug` and `:app:assemblePlayDebug` must
       pass;
     - `tools\audit-dex.ps1` must print `DEX AUDIT: PASS`.
   - **Python repos:**
     - create a `.venv` per README (torch from the cu130 index where needed);
     - run each documented script at least as a smoke test;
     - for the detector, `pipeline/gpu_detect.py` on the validation clip should still rank
       (562, 320) #1 in the R channel inside ROI 480 160 640 400;
     - check recent crash/WHEA logs before any GPU-heavy run, and prefer CPU where enough
       (recent HYPERVISOR_ERROR crashes).
   - **Firmware:** `idf.py build` if ESP-IDF is available; otherwise say it wasn't built.
5. Commit in small, well-described commits per repo.

## Pass 4: prepare the team push ⛔

- Check `git remote -v` for each repo. Then present a push plan:
  - the target GitHub org/repo names and visibility;
  - branch;
  - what each push contains;
  - total size;
  - a final scan for secrets, keys, personal data and large files.
- **Don't create remote repositories or push until the user approves the exact plan,** and
  never force-push. If the user gives the org name, `gh` is installed.

## Constraints

- **Ask before anything irreversible or outward-facing:** pushing, creating remote repos,
  rewriting history, deleting.
- Nothing is permanently deleted; the archive keeps everything.
- **ProtoCam:**
  - lab-first: the Play flavour must keep building and pass its audit;
  - show every `adb` command if one is needed (it shouldn't be);
  - never screenshot the phone or read personal files from it.
- Separate what was measured from what was modelled everywhere in the docs.
- **Finish with a short report:** the final repo map, what moved where, what was archived,
  verification results, and the push plan awaiting approval.
