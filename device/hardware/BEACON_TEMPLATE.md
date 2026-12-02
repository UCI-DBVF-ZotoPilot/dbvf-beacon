# Beacon / insignia template (v0.1, 2026-11-19)

A working design for the landing-pad beacon: geometry, codes, electronics and the drone's
staged handoff. Every choice cites the measurement or model behind it (`FINDINGS.md`
2026-11-19 entries; models in `detector/experiments/pnp_study.py`, `detector/experiments/code_study.py`).
Numbers marked *modelled* come from simulation and still need a bench or field test.

## 1. Requirements, from the evidence so far

| Need | Why (evidence) |
| --- | --- |
| Detectable from ~9 m in clutter | the far stage must find a faint blinking point among swaying foliage and edges (night clips; Phase 1) |
| A code nothing in the scene imitates | on real footage, clutter matched a 1 Hz square wave at 2x the decoy level, coded beacons only at the decoy level (code study) |
| All LEDs carry the same code far away | identical codes add coherently: ~2.5x the z of 4 different codes (code study) |
| Pose from >= 5 LEDs, one raised | flat layouts fail beyond spacing/height ~0.07; one raised LED removes the failures (pnp_study, *modelled*) |
| Stays in view down to ~0.15 m | every flat-ring size leaves the 70 deg view below ~0.3-0.5 m; the last metre is the most-reported field failure (prior-art research) |
| Hardware-timed blinking | crystal timing confirmed 1.000 / 12.300 Hz exactly (night clips); radio activity must not jitter it |
| Dimmable per LED | close range saturates; far range needs full brightness |

## 2. Geometry: nested, asymmetric, one raised LED

**Outer ring (pose from ~4 m down to ~0.5 m): 5 LEDs, ~15 cm span.**
*Modelled* raised 5-LED layout (median lateral error, % gross failures):

| Span | 3 m | 5 m | Out of view at 0.5 m / 0.3 m |
| --- | --- | --- | --- |
| 8 cm | 2.2 cm, 0% | 4.3 cm, 43% | 7% / 8% |
| 12 cm | 1.4 cm, 0% | 2.9 cm, 10% | 13% / 18% |
| **15 cm** | **1.1 cm, 0%** | 2.2 cm, 4% | 14% / 42% |
| 20 cm | 0.9 cm, 0% | 1.7 cm, 0% | 21% / 92% |
| 25 cm | 0.7 cm, 0% | 1.5 cm, 0% | 50% / 100% |

15 cm is the balance point for a pose handoff at ~4 m: ~1-2 cm accuracy with few failures,
fits a ~20 x 20 cm board, and stays in view to ~0.5 m. 20 cm is only needed if pose must
start at ~5-6 m. No size gives usable pose at 9 m (58-94% gross failures).

**Inner cluster (pose below ~0.6 m): 4 LEDs, ~5 cm span, inside the ring.** Covers the last
half metre, where the ring leaves the view.

**Draft coordinates (mm; origin = pad centre, z up; to be finalized on the built board and
then measured to +/-1 mm):**

| LED | Role | x | y | z | Driver |
| --- | --- | --- | --- | --- | --- |
| A | outer | -87 | -73 | 0 | RMT ch0, GPIO 25 |
| B | outer | 70 | -42 | 0 | RMT ch1, GPIO 26 |
| C | outer | 68 | 56 | 0 | RMT ch2, GPIO 27 |
| D | outer | -60 | 71 | 0 | RMT ch3, GPIO 32 |
| E | outer, raised (post) | 40 | 45 | 60 | RMT ch4, GPIO 33 |
| F-I | inner cluster (later) | (-25,-20), (15,-25), (17,10), (-20,17) | | 0 | RMT ch5, GPIO 13 via one MOSFET |

Ring pairwise distances: 67, 99, 110, 119, 129, 146, 160, 172, 184, 202 mm (all differ by
>= 9 mm, chosen by a search for the largest minimum gap); inner cluster at least 45 mm
from every ring LED; spans 157 x 144 mm (ring), 42 x 42 mm (cluster).

Design rules behind these numbers:
- **No symmetry:** all pairwise distances differ, so LEDs can be identified by geometry
  alone (the approach of Faessler et al. 2014: try correspondences, keep the one whose
  reprojection fits).
- **One raised LED** at ~0.4 x span (60 mm for a 150 mm span), off-centre, so the layout is
  non-coplanar.
- **Inner cluster away from the ring**, at least ~40 mm from any ring LED, so blobs never
  merge at the heights where both are used.

## 3. Codes and identity

- **Pad code (far and mid range):** all LEDs blink one shared spread code. Default:
  m-sequence of length 63 at 25 chips/s (2.52 s period); alternative: Manchester-coded
  31-bit m-sequence at 25 chips/s (no low-frequency content). Both were detected from ~1-2 DN
  through MJPEG in the code study. Short cyclic codes avoid clock-slip problems seen
  without synchronization (UVDAR); the crystal timers here drift ~1 ms per minute.
- **Pad identity (several pads):** a different code from one Gold family per pad
  (low mutual correlation).
- **LED identity (close range):** by geometry. Optional symmetry breaker: hold one LED
  steady (distinct time series, harmless far away because steady light is removed by the
  temporal high-pass).
- **Chip rate:** 25 chips/s suits the OV9281's 100 fps MJPEG (codec keeps all rates
  equally). For phone H.264 tests, expect fast codes to lose more signal (keeps ~16-26% vs
  ~30% for 1 Hz). Keep chip rate and decoys away from the drone's own vibration peaks
  (measure them with ArduPilot's IMU batch sampler).

## 4. Handoff plan (stages, gated by rangefinder altitude, with hysteresis)

| Stage | Altitude | What runs | Expected accuracy | Exit / fallback |
| --- | --- | --- | --- | --- |
| A. Acquire | ~9 m (any, >= 4 m) | whole-frame coded detection, 2-10 s; dots or blob combined into one pad estimate | lateral ~ h x tan(attitude error): ~16 cm at 9 m per degree | lock confirmed above decoy threshold for N s |
| B. Approach / track | 9 m -> 4 m | small window around the pad, every frame (100 fps), centroid + attitude; descend at a controlled rate | ~5-16 cm | lost > 1 s: hover, re-acquire (bounded retries) |
| C. Ring pose | enter < 4.0 m, leave > 5.0 m | 5 ring dots identified by geometry, PnP, reprojection error < ~1 px | ~1-2 cm, attitude ~0.2-0.3 deg (*modelled*) | dots missing or bad fit: back to B |
| D. Cluster pose | enter < 0.6 m, leave > 0.8 m (or ring leaving view) | inner cluster PnP | sub-cm (*modelled*) | back to C |
| E. Blind final | < ~0.15-0.2 m | hold the last pose, descend on the rangefinder | - | abort and climb on large error |

Supporting checks: compare rangefinder altitude with the apparent pattern size in pixels
(f x span / h); reject a pose whose implied height disagrees.

## 5. Electronics (prototype)

- ESP32 RMT: one transmit channel per LED (8 available), hardware loop so the code repeats
  with no CPU involvement; RMT carrier at ~39 kHz as per-LED dimming (duty = brightness).
- One GPIO and one resistor per LED (~340 ohm for ~4 mA indicator LEDs); never share a
  resistor between LEDs. Avoid boot strapping pins 0, 2, 5, 12, 15 and input-only 34-39.
- BLE control (phone app such as nRF Connect first, ProtoCam later): set mode/code, chip
  rate, per-LED brightness and mask; read back state; settings persist across restarts.
- Later: high-power emitters with driver transistors, wavelength and bandpass decided by
  the daylight and OV9281 tests.

## 6. Brainstorm: ideas to evaluate later

- **Hybrid active + passive pad:** a printed AprilTag/ArUco under the LEDs gives robust
  daylight pose at 0.3-3 m; LEDs cover night and long range.
- **Matte black pad surface:** raises LED contrast and suppresses glints near the LEDs.
- **Wide-angle LEDs or diffusers:** keep brightness stable when the drone is off-axis.
- **Brightness schedule:** dim as the drone descends (drone-side BLE command, or
  altitude-triggered), to avoid saturation and blooming at close range.
- **Two codes at once:** a far code and a near code on different channels to make handoff
  explicit.
- **Pad heading:** the asymmetric layout gives full yaw for alignment of the payload.
- **Synchronized beacon clock:** time-stamp the code start over BLE so the drone can search
  phase faster.

## 7. Open questions (need data)

Daylight glare with/without bandpass; OV9281 MJPEG quality and close-range focus; LED
saturation and bloom shape (not modelled); real coded-beacon detection (only simulated so
far); dot merging during motion blur; the drone's vibration spectrum.

---

# Template v0.2: compact single-PCB beacon (2026-11-19, recommended)

> **v0.3 (2026-11-19, revised after verification):** `device/hardware/BEACON_PCB_v0.3.md` and
> `device/hardware/BOM_v0.3.md` cover:
> - the LED: 660 nm hyper red, with a 660 nm bandpass filter on the camera;
> - the radio chip: XIAO nRF54L15;
> - the battery: a protected 350 mAh LiPo;
> - the full-descent localization check.
>
> The far emitter below is optional (DNP).

**Key insight.** The beacon's size only sets *pose* accuracy, and full pose is only needed
near touchdown. Above ~1.5 m, lateral centring comes from the detected point plus the
drone's rangefinder and attitude (error ~ h x tan(attitude error): ~3.5 cm at 2 m per degree,
shrinking as it descends); yaw is easy at any size. This is the same split as IR-LOCK (one
bright point + rangefinder) and NASA's AVGS docking sensor (separate long- and short-range
targets).

## Requirements check (*modelled*, raised 5-LED pose layout, pnp_study.py)

| Span (raised height) | 0.5 m | 1 m | 1.5 m | 2 m | 3 m | yaw, any height to 3 m |
| --- | --- | --- | --- | --- | --- | --- |
| 4 cm (8-16 mm) | 0.05-0.09 cm | 0.43-0.64 cm | 0.65-1.15 cm | 1.9-3.4 cm, 2-20% gross | 4-5.6 cm, 26-56% gross | median <= 0.2 deg, 95th pct <= 0.6 deg |
| 5 cm (10-20 mm) | 0.05-0.07 | 0.33-0.58 | 0.68-0.84 | 1.9-2.8 cm, 0-8% | 3.7-4.7, 24-46% | same |
| 6 cm (24 mm) | 0.03 | 0.30 | - | 1.4 cm, 0% | 2.9 cm, 9% | same |

- 1-2 deg yaw: met by every compact size from ~3 m down (median 0.1-0.2 deg).
- ~1 cm position: met below ~1.5 m by a 5 cm layout (sub-mm at 0.5 m).
- In view down to ~0.15 m (5 cm: ~84%), so a separate inner cluster is optional.
- 30 ft detection depends on brightness and the code, not size: a dedicated wide-angle
  emitter provides it, and at 9 m all LEDs merge into one point.

## Proposed board (draft dimensions)

| Element | Choice | Notes |
| --- | --- | --- |
| PCB | 50 x 50 mm (or 55 mm round), 4-layer, copper pour for heat | ESP32 module on the back (ESP32-WROOM 18 x 25.5 mm; a smaller ESP32-C3/S3 also works if all pose LEDs share one code) |
| Far emitter | 1 high-power wide-angle LED at the centre, MOSFET-driven, 0.3-0.5 A pulsed, own RMT channel | NIR: OSRAM SFH 4716AS (850 nm, 150 deg, ~300 mW/sr at 1 A); visible: OSLON SSL 150 deep red (660 nm, 150 deg). Wavelength still decided by the daylight/OV9281 tests |
| Pose LEDs | 4 small wide-angle LEDs (e.g. OSRAM SFH 4053, 0402, 140 deg) on an asymmetric quadrilateral ~45 mm across, plus 1 raised on a 12-20 mm post (pin header, brass standoff or printed post) | 1-20 mA each from GPIO + resistor; keep >= 15-20 mm from the far emitter so its bloom does not touch them |
| Optional micro-cluster | 3 tiny LEDs on a ~10-12 mm triangle | only if the drone must see the pad below ~0.15 m (lens focus at that range is doubtful) |
| Optional passive layer | small AprilTag on the board surface | daylight backup for the last metre |

Overall: ~50 x 50 mm footprint, ~15-25 mm tall with the post, vs ~160 x 150 mm (+60 mm post)
for v0.1: roughly 10x less area.


## Searched layout for the compact board (v0.2.1, 2026-11-19)

Constraints: LEDs inside the 50 x 50 mm board with 2 mm margin; >= 15 mm from the central far
emitter (glare keep-out); >= 14 mm between any two LEDs (no merging); one flat LED per
quadrant and quadrilateral area >= 1200 mm^2 (pose conditioning); E on a 15 mm post.
Objective: the six top-view distances between the flat LEDs A-D as different as possible
(the raised LED's apparent position shifts with tilt, ~2.6 mm per 10 deg on a 15 mm post, so
it is identified as "the fifth LED", or by a distinct code, not by distance).
File: `device/hardware/beacon_layout_v0.2.json`.

| LED | x (mm) | y (mm) | z (mm) | distance from far emitter |
| --- | --- | --- | --- | --- |
| A | 19.0 | 19.3 | 0 | 27.1 |
| B | -19.9 | 12.0 | 0 | 23.2 |
| C | -22.6 | -17.9 | 0 | 28.8 |
| D | 21.3 | -15.3 | 0 | 26.2 |
| E (raised) | -2.6 | 20.5 | 15 | 20.7 |
| F (far emitter) | 0 | 0 | 0 | - |

Flat-LED distances 30.0, 34.7, 39.6, 44.0, 49.4, 55.8 mm (all >= 4.4 mm apart; ~2.7 px at
1.5 m); minimum LED separation 19.3 mm; quadrilateral area 1334 mm^2. On a 5 cm board the
ten distances of all five LEDs can only be separated by ~2.5 mm, which is why identification
uses the four flat LEDs.

*Modelled* pose for this exact layout (300 trials per height): 0.07 cm at 0.5 m, 0.47 cm at
1 m, 0.82 cm (95th pct 1.9) at 1.5 m with 0% gross failures; 2.6 cm and 7% gross at 2 m;
yaw median <= 0.2 deg to 5 m; in view 91-95% of the time at 0.15-0.3 m.

## Revised handoff

| Stage | Altitude | Source of each quantity |
| --- | --- | --- |
| Acquire / approach | 9 m -> ~3 m | position: point centroid + rangefinder + attitude; yaw: not needed |
| Yaw lock | ~3 m -> 1.5 m | yaw from the pose ring (~0.2-0.6 deg); range from the rangefinder (pose range is weak here); tilt from the IMU |
| Full pose | < ~1.5 m (leave > 2 m) | 6-DoF PnP from ring + raised LED (sub-cm) |
| Blind final | < ~0.15 m | last pose + rangefinder + heading hold |

## Firmware implications (for v4)

- **Time-multiplex** the far emitter and the pose LEDs (e.g. far emitter carries the code;
  pose LEDs light on alternate chips or frames), so the saturated far spot never shares a
  frame with the precision dots (research suggestion; to test).
- Brightness schedule: dim pose LEDs at close range to keep them unsaturated (centroid
  accuracy needs unsaturated spots ~1-2 px wide).

## Risks specific to the compact design

MJPEG compression and saturation may limit centroid precision well above the ~0.05-0.1 px
assumed; far-emitter bloom near the pose LEDs; the beacon should lie level (or report its
tilt) for IMU-based disambiguation; thermal load of the far emitter at high duty; part
lifecycle (SFH 4726AS is not for new designs; confirm SFH 4716AS).
