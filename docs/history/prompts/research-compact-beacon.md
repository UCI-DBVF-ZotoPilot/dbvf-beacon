# Research prompt: making the LED landing beacon as small as possible (PCB-scale)

Research only: do not install, build or run anything, and do not modify files. Use web
search and primary sources (papers, datasheets, product pages, repos). Mark anything you
could not verify.

## Context (ground truth from our project)

- A drone with a downward OV9281 camera (1280x800 mono, global shutter, 70 deg HFOV,
  fx ~ 914 px, MJPEG 100 fps; ~1 cm per pixel at 9 m) must find a ground beacon from ~9 m
  (30 ft), descend, and localize to ~1 cm with ~1-2 deg yaw near touchdown.
- Current design (template v0.1): 5 LEDs in an asymmetric ring ~15 cm across with one LED
  raised ~6 cm (non-coplanar breaks the planar PnP ambiguity), plus a ~4-5 cm inner cluster
  for the last ~0.5 m; all LEDs blink one shared spread code (m-sequence / Manchester,
  25 chips/s) driven by an ESP32 RMT peripheral; LEDs identified by geometry.
- Our models: pose error scales roughly with height^2 / span; a 15 cm ring gives ~1 cm at
  3 m; no ring gives usable pose at 9 m (there the beacon is a single detected point and
  lateral position comes from the blob centroid plus the drone's attitude estimate). Every
  ring leaves the 70 deg view below ~0.3-0.5 m. Far detection depends on brightness and the
  code, not on beacon size; unresolved LEDs sharing a code add coherently.
- The user wants the beacon as small as possible, ideally a single PCB, while keeping:
  detection from 30 ft, ~1 cm localization and 1-2 deg yaw near touchdown, staged handoff.

## Questions

1. **Prior compact active markers.** Sizes, LED counts, layouts and achieved accuracy of
   compact active LED/IR markers: IR-LOCK MarkOne beacon (size, power, LED array), active
   LED pose targets (Faessler et al. 2014 RPG; Vicon/OptiTrack active markers; LED-based
   fiducials), UVDAR LED boards, active landing pads in drone delivery or docking stations,
   optical tracking constellations in VR (Oculus/Meta Constellation, HTC lighthouse is not
   LED-constellation but note), spacecraft docking LED targets (e.g. NASA/ESA proximity
   operations, AVGS-style targets), any "nested" or multi-scale LED targets.
2. **Minimum geometry.** Evidence on how small a non-coplanar LED target can be for a given
   range and accuracy (rule-of-thumb formulas relating span, range, centroid accuracy and
   pose/yaw error; PnP error propagation papers). How do others raise LEDs off a PCB
   (standoffs, side-emitting LEDs, stacked boards, LEDs on a 3D-printed fixture)?
3. **Centroid accuracy as the lever.** Achievable sub-pixel centroid precision for small
   bright blobs (e.g. 0.02-0.1 px) and what limits it (saturation, defocus, motion blur,
   pixel response non-uniformity); diffusers or deliberately defocused spots to improve
   centroiding. Does a smaller target with better centroids beat a bigger one?
4. **LED component choices for a small board.** High-radiance SMD LEDs (visible deep red and
   NIR 850/940 nm) with wide viewing angles (120-150 deg) for off-axis visibility at 9 m;
   radiant intensity per mA; drivers for pulsed operation; footprint sizes; thermal limits;
   whether a single central high-power emitter for far acquisition plus small low-power
   LEDs for close pose is the usual pattern.
5. **Alternatives that shrink the target:** passive fiducial (AprilTag/ArUco) printed on the
   PCB silkscreen/surface for the last metre; coded LED arrays; a camera with a narrower
   secondary lens; using the drone's rangefinder + IMU so that only yaw and lateral offset
   must come from the beacon; any results on landing accuracy vs marker size.
6. **Recommendation:** the smallest practical design (dimensions in mm, LED count and
   layout, raised-LED height, far-acquisition emitter), and what requirement must be relaxed
   or delegated (to IMU/rangefinder) at which altitude to make it work. List risks.

## Output

A structured report (~1000-1500 words): table of prior compact markers (size, LEDs, range,
accuracy, source); rules of thumb with their sources; LED part shortlist with key specs and
links; recommended compact design with dimensions; risks; sources (URLs). Mark anything
unverified.
