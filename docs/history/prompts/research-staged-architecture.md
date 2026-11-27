# Research prompt: prior art for staged LED-beacon acquisition, tracking and precision landing

You are researching whether a proposed architecture is sound, by finding what others
built for the same or closely related problems, what worked, and what failed. Research
only: do not install or run anything. Use web search and read primary sources (papers,
docs, repos, competition reports, post-mortems). Separate verified facts (with links)
from claims you could not verify.

## Our problem and proposal (ground truth from our project)

- **Mission:** a drone finds a ground payload marked with LEDs, descends from ~9 m
  (30 ft) and localizes to centimetre accuracy for landing/pickup. Downward camera:
  OV9281 (1280x800 mono, global shutter, 70 deg HFOV, fx ~914 px, MJPEG 100 fps). At
  9 m one pixel ~ 1 cm of ground. Daylight outdoor use over grass, concrete, foliage.
- **What we measured so far:** a single blinking LED is found by registering frames
  (homography + optical flow) and per-pixel lock-in / matched filtering over seconds of
  video. On real phone footage (night, 61 s clips) the beacon was the #1 hit in every
  beacon-on clip, down to a 0.6 DN step at 12.3 Hz; false hits come from foliage in
  wind, alignment shimmer at edges, codec keyframes and light flicker. Background
  clutter at 1 Hz is ~4x higher (in z) than at 12.3 Hz. A small learned classifier
  trained on one scene did not transfer to another.
- **Proposed design (to evaluate):**
  1. *Acquisition* from ~9 m: whole-frame temporal detection of a coded blink (each LED
     has its own Manchester or pseudo-random code; far away the constellation is a
     single blob carrying the sum of the codes). Slow (seconds), thorough, run once.
  2. *Tracking* during descent: small region of interest, per-frame detection + blink
     check, low latency for the flight controller; re-acquire on loss.
  3. *Localization* below ~2 m: LEDs resolve into separate dots; identify each by its
     code; solve PnP (>= 4 non-collinear LEDs) for full 6-DoF pose relative to the pad;
     possibly nested layouts (wide outer, tight inner) because the field of view shrinks
     to ~0.7 m at 0.5 m height.
  - Open design choices: LED spacing (5 cm = one blob at 9 m, resolves below ~3 m;
    20 cm = resolvable even at 9 m, ~20 px apart), number and geometry of LEDs, code
    type and chip rate (camera limits ~25 chips/s), visible red vs NIR 850/940 nm with
    bandpass, exposure/brightness control as range shrinks (saturation, bloom), handoff
    logic between stages. Known geometric fact: at 9 m a 1 deg attitude error moves the
    ground estimate ~16 cm, at 1 m ~1.7 cm, which is why the final fix should come from
    the constellation's own pose, not from the drone's attitude estimate.

## Questions

1. **Prior systems, closest first.** What have others built, and with what results
   (ranges, accuracy, update rates, conditions), for: active LED/IR beacon precision
   landing (IR-LOCK / MarkOne with PX4 and ArduPilot precision landing; other IR
   beacon sensors); active LED marker pose estimation (e.g. Faessler et al. 2014,
   monocular pose from IR LEDs, RPG Zurich; Vicon-like LED constellations; UVDAR /
   UVDAR-COM from CTU-MRS for relative localization with blinking UV markers; AMT
   active blinking marker tracking, arXiv 2502.01172); passive fiducial landing pads
   with nested/fractal markers (AprilTag/ArUco nested pads, WhyCon/WhyCode, "fractal
   ArUco"); competitions (MBZIRC landing on a moving vehicle, IMAV, others); ship-deck
   and moving-platform landing with light patterns; optical camera communication used
   for beacon ID. Include commercial delivery/landing systems if documented.
2. **Staged vs unified.** Do successful systems use a coarse-to-fine staged pipeline
   (detect far, track, then precise pose near), a single detector for all ranges, or a
   learned end-to-end model? What handoff criteria and failure handling do they use
   (hysteresis, re-acquisition, fusing with GPS/IMU/rangefinder)?
3. **Failure stories and pitfalls.** Documented failures or limitations: sunlight
   interference and saturation (especially with IR beacons), close-range saturation
   and bloom, defocus near the ground, the "last metre" where the pad leaves the field
   of view or is occluded by landing gear/downwash/dust, symmetric constellation
   ambiguity and PnP pose flips, mis-identification of LEDs, latency/controller
   instability during handoff, false locks on other light sources, rain/fog, battery
   and heat of high-power LEDs, regulatory/eye-safety issues.
4. **Design parameters that worked.** Reported LED counts, layouts and spacings,
   wavelength choices and filters, modulation/code schemes and rates, exposure strategies
   across range, and the accuracy achieved at given distances. Any comparison of
   blinking/coded vs steady beacons for robustness.
5. **Reusable open source.** Repos we could adopt or learn from (licence, maintenance
   status, language), e.g. ctu-mrs/uvdar, PX4/ArduPilot precision landing code, LED
   marker pose estimators, OCC decoders.
6. **Verdict.** Given the evidence, is the 3-stage design smart? What would you change
   (stage boundaries, per-LED codes vs one code, spacing, nested layouts, sensor fusion),
   and what are the top 3 risks to test first?

## Output

A structured report (~1200-1800 words): a table of prior systems (what, sensor, beacon
type, range, accuracy, stage structure, outcome, source); a "staged vs unified" synthesis;
a pitfalls list with mitigations people used; concrete parameter recommendations with
their evidence; reusable code with licences; the verdict and top risks; sources (URLs).
Mark anything unverified.
