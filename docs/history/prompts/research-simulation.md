# Research prompt: simulation environment for coded LED beacons and constellations

You are researching how to SIMULATE a specific vision problem so that a detector can be
designed and stress-tested before hardware is built. Research only: do not install or
run anything. Use web search and read primary sources (docs, papers, repos). Separate
verified facts (with links) from claims you could not verify.

## The system being simulated (ground truth from our project)

- **Mission:** a drone finds and lands on a ground payload marked by blinking LEDs. It
  must acquire the beacon from ~9 m (30 ft) looking straight down, track it while
  descending, and localize precisely (target: centimetres) in the last ~2 m.
- **Camera (target):** Arducam B0332, OmniVision OV9281, 1 MP (1280x800) monochrome,
  **global shutter**, no IR-cut filter, M12 lens 70 deg HFOV (fx ~ 914 px), outputs
  **MJPEG** (intra-only, lossy) at 100 fps over USB. At 9 m one pixel covers ~1 cm.
- **Camera (current test data):** Android phone, rolling shutter, H.264 at ~8 Mbps with a
  1 s keyframe interval, 100 fps, colour (luma used), real handheld footage day and night.
- **Beacon (current):** ESP32, red LED, crystal-timed square wave at 1.0 or 12.3 Hz, PWM
  dimming at 39 kHz; measured steps from 76 DN down to 0.6 DN after the phone codec.
  Observed: at 12.3 Hz the step after the phone codec was ~8x smaller than at 1 Hz at
  nominally the same brightness (cause unknown: codec temporal smoothing suspected).
- **Beacon (planned):** a constellation of 3-5 LEDs (spacing 5-20 cm, possibly nested
  layouts), each LED blinking its own code (Manchester or pseudo-random / m-sequence /
  Gold codes) with chip rates up to ~25 chips/s (100 fps camera); visible deep red or
  NIR 850/940 nm, possibly with a bandpass filter.
- **Detector (current):** register every frame to a reference (ORB + RANSAC homography
  + DIS optical flow residual), spatial high-pass, then per-pixel lock-in / matched
  filtering against the known waveform (streaming accumulators, decoy frequencies for
  an empirical false-alarm level). Close range will add per-LED dot detection,
  per-LED code identification and PnP pose (OpenCV solvePnP).
- **What fooled the detector so far:** wind-blown foliage, alignment shimmer at
  high-contrast edges, hand-sway harmonics, codec keyframe pulses, streetlight flicker
  aliasing (120 Hz at 100 fps). Clutter, not sensor noise, sets the floor.
- **What we already have:** an injector that adds synthetic LEDs (known amplitude,
  Gaussian PSF, waveform, colour, optional code) into REAL recorded footage through the
  measured camera motion (homography + flow), optionally re-encoded (x264 / NVENC /
  MJPEG), then re-stabilized; validated against real LEDs (fast path ~1.1x optimistic
  vs the raw path).
- **Compute:** Windows 11, RTX 5080 Laptop GPU (16 GB; it crashed when GPU memory
  spilled into RAM, so memory-bounded tools matter), Python 3.14, PyTorch cu130, OpenCV,
  PyAV. No Linux box. Prefer Python-scriptable tools.

## Questions

1. **What do practitioners use today to simulate small active light sources seen by a
   moving camera**, for (a) far-range detection (sub-pixel to few-pixel blobs, faint,
   temporally modulated) and (b) close-range pose from an LED constellation? Cover at
   least: hybrid "real background footage + analytic/rendered injection" (as we do);
   Blender (Cycles/EEVEE, BlenderProc, bpy scripting); Unreal-based (AirSim, its
   successors such as Colosseum / Project AirSim status in 2025-2026); NVIDIA Isaac Sim /
   Omniverse RTX sensors; Gazebo (Harmonic) with PX4 SITL (including any precision-
   landing / IR-LOCK beacon simulation); Flightmare; Mitsuba 3. For each: can it script
   per-frame LED intensity at 100 fps, model global vs rolling shutter, exposure
   integration of PWM/pulsed light, defocus, saturation/bloom, lens distortion, and
   produce ground-truth pose? Install effort and fitness on Windows + RTX 50-series.
2. **Camera and codec realism.** Which effects matter most for a temporal detector, and
   what are standard models: heteroscedastic (Poisson-Gaussian) sensor noise, fixed-
   pattern noise, ISP/gamma, exposure integration and sub-frame timing of LED edges,
   rolling-shutter banding of modulated light, MJPEG/H.264 compression effects on small
   blinking points (does H.264 P-frame coding temporally smooth fast changes? any
   literature or measurements), motion blur from drone vibration/attitude changes.
3. **Realistic drone motion.** Sources of real or synthetic drone camera trajectories
   (hover, descent, wind, vibration spectra) to drive simulated footage; public datasets
   of downward-looking drone video over grass/concrete/foliage (with licences) usable as
   backgrounds; any datasets with blinking/modulated lights.
4. **Validation practice.** How do others validate synthetic data against real data for
   small-target / marker detection (sim-to-real gap, domain randomization, what failed)?
5. **Recommendation for us:** given the above, which simulation stack (or combination)
   gives the most decision-relevant fidelity per hour of effort for: (a) choosing the
   beacon code and chip rate, (b) choosing constellation spacing/layout vs height, (c)
   estimating close-range PnP accuracy including saturation and defocus, (d) generating
   training data for a learned clutter-rejection stage. Say what to build ourselves
   (e.g. an analytic renderer in NumPy/PyTorch) vs what to adopt.

## Output

A structured report (~1200-1800 words): a ranked recommendation with a one-paragraph
rationale each; a table of candidate tools x capabilities (per-frame LED control,
shutter model, exposure integration, defocus/bloom, ground-truth pose, Windows/RTX 50
support, effort); the 5 camera/codec effects that most need modelling, with standard
models and references; pitfalls others hit; and a list of sources (URLs). Mark anything
unverified.
