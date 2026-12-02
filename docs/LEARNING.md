# Finding a faint blinking light from a moving camera: a first-principles guide

This document teaches the ideas behind this project from the ground up: what a camera
measures, why a blinking light can be found even when it is invisible in every single
frame, what goes wrong in the real world, and how the pipeline was built, tested and
redesigned. It assumes no computer-vision background. Each section starts from a principle,
shows how it appears in this project (with real numbers from `FINDINGS.md`), and points to
the references in `docs/RESOURCES.md` so you can go deeper.

Reading order: Parts I-III are the foundations, Part IV is the history of the pipeline,
Parts V-VII are the current design questions, Part VIII is a set of exercises to rebuild it.

---

## Part I. Foundations: signals, noise and detection

### 1. An image is a grid of measurements

A digital camera is an array of light meters. Each pixel counts photons during the
**exposure time** and reports a number, usually 0-255 for 8-bit video. These numbers are
called **digital numbers (DN)**. A frame from the OV9281 is 1280 x 800 such numbers; a phone
frame here is 1280 x 720 or 1280 x 800.

Two facts about every measurement matter for everything that follows:
- It contains **signal** (light from the scene) plus **noise** (random variation from
  photon counting, electronics, and later compression). Even a perfectly still scene gives
  slightly different numbers in every frame. Photon noise follows Poisson statistics, and
  sensor electronics add roughly Gaussian noise; together this is the "Poisson-Gaussian"
  model (Foi et al. 2008), standardized for cameras in EMVA 1288.
- It is an **average over the exposure**. If the light changes during the exposure, the
  pixel reports the time-average. This is why a fast-blinking LED can look half-on.

### 2. A video is a block of numbers in space and time

Stack frames and you get a 3-D block: x, y and time. Fix one pixel and read down the time
axis, and you get a **time series**: that spot's brightness, 100 times a second. Finding a
blinking beacon is then a question about time series: *which of the million pixels has a
time series that rises and falls in the beacon's rhythm?* Most of this project is about
asking that question well.

### 3. Signal-to-noise ratio and the square-root law

The **signal-to-noise ratio (SNR)** compares the size of what you look for to the size of
the random variation. Suppose the beacon adds 0.6 DN when on and the noise varies by
about 2 DN per frame (both measured in this project). In any one frame the beacon is buried.

Averaging changes that. Average N independent measurements and the signal stays the same
while the noise shrinks by a factor of the square root of N. So SNR grows like sqrt(N).
With 3,000 ON frames and 3,000 OFF frames in a minute of video, the noise on the difference
of their averages is about 2 x sqrt(1/3000 + 1/3000) ~ 0.05 DN, so a 0.6 DN step stands out
by ~12 standard deviations. In the night recordings a 0.6 DN beacon at 12.3 Hz was in fact
detected at z = 16 (Part IV, step 9). **Time is the lever that turns invisible into detectable.**

The catch is that the square-root law needs the noise to be independent from frame to
frame. Real-world noise often is not (Section 6), and that difference turned out to be the
central difficulty of the project.

### 4. The matched filter: correlate with what you expect

If you know the shape of the signal you are looking for, the best linear detector in
white Gaussian noise is to **correlate the data with that shape** (Turin 1960). For a
blinking beacon that means: add up the brightness during frames when the beacon should be
ON, subtract the brightness during frames when it should be OFF. This is called a
**matched filter**. Plain averaging would destroy the blink (on and off average out); a
*signed* average keeps it.

Three practical complications, and the standard answers:
- **Unknown start time (phase).** The camera does not know when the beacon started its
  cycle, so try many phase offsets (50 in this project) and keep the best.
- **Slightly unknown rate.** A cheap timer drifts; try a few nearby frequencies. The original
  firmware actually blinked at 0.990 Hz, not 1.000 Hz, because each half-period also waited
  for a serial print. The crystal-timed firmware v2 is accurate to ~20 parts per million.
- **Scale.** To compare pixels, divide the correlation by its expected noise level. The
  result is a **z-score**: how many standard deviations above chance this pixel's match is.

**Look-elsewhere effect.** Trying 50 phases x 7 frequencies x a million pixels means
hundreds of millions of tries. Some will score high by chance. A z of 5 is remarkable for one
test and unremarkable for a million. Any threshold must account for how many places were
searched. This is the same "multiple comparisons" problem as in particle physics or genome
scans, and it is why this project calibrates against **decoys** (Section 7).

### 5. Periodic signals and the frequency view

Any repeating signal can be written as a sum of sine waves at multiples of its basic
frequency (Fourier series). A 50%-duty square wave contains only **odd harmonics**, with
amplitudes falling as 1, 1/3, 1/5, 1/7... of the fundamental. Two consequences used here:
- **A lock-in amplifier** (Scofield 1994) measures a signal at a known frequency by
  multiplying by sine and cosine at that frequency and averaging. Doing this for the
  fundamental and the 3rd, 5th and 7th harmonics, with running sums per pixel, is
  equivalent to correlating with a square wave at *every* phase at once. This is what makes
  the streaming detector possible: per pixel you keep a few dozen running totals, never the
  video itself.
- **Shape tells you what a signal is.** A real square-wave beacon has a 3rd harmonic about
  1/3 of its fundamental; a swaying branch moves smoothly (almost no 3rd harmonic). In the
  project's diagnosis, the top false hits had a 3rd-to-1st harmonic ratio of 0.10 against
  0.30 for injected LEDs.

The **spectrum** of a signal (its power at each frequency) is the frequency view. The
spectrum of the noise is just as important: if the noise is strong at 1 Hz and weak at
12 Hz, a beacon blinking at 12 Hz faces much less competition. This was measured on the
project's footage: 21-26 times less noise power at 10-14 Hz than at 1 Hz (FINDINGS, Phase 5).

### 6. Real noise is coloured, and that breaks naive statistics

"White" noise has equal power at all frequencies and no memory from one frame to the next.
Real background noise in this project was **coloured** (more power at low frequencies,
called "red") and strongly correlated in time: the brightness at a pixel in one frame
predicts the next frame (correlation 0.75-0.82). The causes were physical:
- the hand-held camera sways at 0.3-0.7 Hz, and alignment is never perfect, so
  high-contrast edges shimmer at those frequencies;
- wind moves leaves and branches;
- the phone's codec rebuilds the picture every second (a "keyframe"), adding a 1 Hz pulse.

When noise is correlated, sqrt(N) averaging overstates the gain, and z-scores computed as
if the noise were white become **inflated**. Measured here: across pixels the z-score's
spread was 3.35 instead of 1.0, and the largest scores at decoy frequencies reached 36
where white noise would give at most ~5.7. Inflation was largest at 0.71 Hz (near the
sway), which is why the first blind search picked swaying branches over the real LED.

Three standard remedies (Kay 1998 for the theory):
- **Whitening / generalized least squares (GLS):** estimate each pixel's noise spectrum and
  weight frequencies by 1/noise power before correlating. It equalizes frequencies, but
  it needs good noise estimates, which short clips do not provide (Section 13).
- **Nuisance regression:** model known disturbances (slow drift, keyframe pulses, camera
  motion) and subtract them before testing.
- **Choose a quiet frequency:** put the beacon where nature is quiet (fast blinking), the
  most effective fix found.

### 7. Detection theory: thresholds, false alarms and the empirical null

A detector outputs a score; a threshold turns scores into decisions. Two error rates
compete: the **probability of detection (Pd)** of a real beacon and the **false-alarm rate**
on empty scenes. Plotting Pd against false alarms as the threshold moves gives a **ROC
curve**. Radar engineers solved the "where to put the threshold" problem decades ago with
**CFAR** (constant false-alarm rate) methods: estimate the local noise level from the data
itself and scale the threshold to it (Richards 2014).

This project uses two CFAR-style ideas:
- **Decoy frequencies (or random decoy codes).** Run the identical search at frequencies
  where no beacon exists, in the same video. Whatever scores appear there are, by
  definition, what clutter can produce. A detection counts only if it beats the decoys.
  This is an **empirical null**: the threshold comes from the data, not from a textbook
  distribution that the data violates.
- **Per-frequency normalization (`olsn`).** Each frequency's score map is standardized by
  its own median and spread across pixels, removing frequency-dependent inflation.

False alarms are counted **per megapixel-second (Mpx.s)** of searched video, so different
clip sizes and lengths compare fairly. A limit to remember: you cannot measure a false-alarm
rate lower than about one per amount of footage examined. A 7.5 s clip gives ~4 Mpx.s, so
rates below ~0.25/Mpx.s cannot be resolved; a minute gives ~0.002/Mpx.s. More footage of
empty scenes is the only way to measure rarer false alarms.

---

## Part II. The camera and the world

### 8. The pinhole camera and how big things look

A camera maps a 3-D point to a pixel by perspective projection (Hartley and Zisserman
2004). The key number is the **focal length in pixels**, f (~914 px for the OV9281's 70
degree lens). An object of size S at distance h appears f x S / h pixels long. Consequences:
- **Ground sampling distance:** at 9 m height one pixel covers h / f ~ 1 cm of ground.
- **Constellation spacing:** LEDs 20 cm apart appear 20 px apart at 9 m, 61 px at 3 m,
  183 px at 1 m (Section 15).
- **Field of view shrinks near the ground:** at 0.5 m the camera sees only ~0.7 m across,
  so a large pad leaves the view in the last half metre, the most common failure in
  published landing systems.
- **Tilt errors grow with height:** a 1 degree error in the drone's attitude moves the
  estimated ground point by h x tan(1 deg): 16 cm at 9 m, 1.7 cm at 1 m. Close-range
  precision must therefore come from the beacon's own geometry, not from the drone's
  attitude sensors.

### 9. Shutters and exposure

A **global shutter** (OV9281) exposes all pixels at the same instant; a **rolling shutter**
(phones) exposes rows one after another over a few milliseconds. A light that blinks during
readout appears as stripes, and mains-powered lights (120 Hz flicker in the US) alias to a
false 20 Hz flicker at 100 frames per second.

Because each pixel averages over its exposure, a blink edge inside an exposure produces an
in-between value. The simulation models this exactly (`codes.Waveform.exposure_fraction`).
The firmware dims the LED with 39 kHz PWM (pulse-width modulation); with millisecond
exposures this averages out, but with very short daylight exposures (tens of microseconds)
it may alias, which is worth checking on the real camera.

### 10. Compression: intra-frame vs inter-frame codecs

Video is compressed before it is stored or sent, and compression is lossy: it discards what
it judges invisible. Two families behave very differently for a faint blinking point:
- **Intra-frame (JPEG/MJPEG):** each frame is compressed on its own using the discrete
  cosine transform and quantization (Wallace 1992). Tiny, faint details lose amplitude, but
  each frame is independent. The OV9281 outputs MJPEG.
- **Inter-frame (H.264, used by phones):** most frames are coded as differences from
  earlier frames (P-frames), with a full keyframe periodically (here every 1 s)
  (Wiegand et al. 2003). Small differences are often quantized to zero or skipped, so a
  brightness change that lasts only a few frames may never be fully transmitted.

Measured in this project by injecting identical synthetic beacons and re-encoding:
- phone-like H.264 at 8 Mbps kept ~30% of a 1 Hz beacon's signal but only **~7-8% of a
  12.3 Hz beacon's**, explaining why the real 12.3 Hz beacon's step was 8x smaller than
  the 1 Hz one at nominally the same brightness;
- MJPEG kept roughly the same fraction at all rates (~25-40% at high quality on footage that
  was already compressed once), so the fast-blink penalty is an inter-frame effect;
- higher bitrate helps (50 Mbps H.264 kept ~70-75% at 1 Hz).

Lesson: the codec is part of the sensor. Always test a detector with the real codec in
the loop.

### 11. The light budget: will the beacon even be visible?

Whether a beacon is detectable depends on **contrast**: the LED's contribution to its
pixel compared with the ground's. A first-principles radiometric model (`link_budget.py`,
`ir_decision.py`) multiplies the LED's radiant intensity, the sun's spectrum, the ground's
reflectance, the sensor's spectral sensitivity (quantum efficiency) and any optical filter:
- Grass reflects ~5% of red light but ~48% of near-infrared (chlorophyll absorbs red;
  leaf structure scatters NIR). So over vegetation a red LED stands out and an 850 nm LED
  does not, unless a narrow bandpass filter removes everything else.
- Sunlight has a water-vapour absorption dip near 940 nm, which makes 940 nm + bandpass
  attractive over man-made ground.
- With a 1 W emitter, even unfiltered options reach contrast ~9-55 at 9 m in the model, so
  in daylight the choice depends more on whether the camera must also see normally (a
  bandpass filter blinds it to everything else), on covertness, and on sun glints, than on
  raw contrast. These numbers are modelled (+/- 2x) and need a bench measurement.

---

## Part III. Making pixels mean places: registration

A hand-held or flying camera moves, so a fixed pixel watches different ground over time.
**Registration** warps every frame onto a reference frame so that each pixel always shows
the same physical spot. It is the step that makes per-pixel time series meaningful.

### 12. Features, matching, RANSAC, homography and optical flow

1. **Features.** Find distinctive points in each image (corners, crack ends) and describe
   each with a short binary fingerprint. ORB (Rublee et al. 2011) is fast and free.
2. **Matching.** Pair fingerprints between a frame and the reference by Hamming distance
   (count of differing bits). On a GPU, all pairs can be compared with one matrix multiply.
3. **Robust fitting (RANSAC, Fischler and Bolles 1981).** Some matches are wrong. RANSAC
   repeatedly fits a model to a random minimal set of matches and keeps the model that most
   matches agree with, ignoring the rest.
4. **Homography.** The model is a 3 x 3 matrix that maps one view of a *flat* surface to
   another (Hartley and Zisserman 2004). The ground is roughly flat, so one homography per
   frame removes most camera motion.
5. **Residual optical flow.** The world is not flat (trees, objects, parallax), so a dense
   optical-flow step measures the small leftover shifts everywhere. Classic local alignment
   is Lucas-Kanade (1981); this project uses OpenCV's DIS flow (Kroeger et al. 2016).

How much this matters was measured directly: next to a high-contrast edge, the real LED's
pixel fluctuated by 15.9 DN with the homography alone and by 4.6-4.7 DN with dense flow. A
simpler GPU tile-based alignment tried during the redesign could not match dense flow and
was set aside. Registration quality, more than detector cleverness, sets the floor near
edges. Registration failures still happen during fast motion (3% of frames in the turbulent
night clip); those frames borrow the nearest good alignment.

---

## Part IV. How the pipeline grew

### 13. From the first detection to a calibrated, tested detector

1. **First detection (day, 37 ft, phone).** Registration + spatial high-pass (subtract a
   blurred copy of each frame so only small things remain) + per-pixel matched filter at 1
   Hz with decoys. The real red LED was found at the right place by margin over decoys. But
   in a blind whole-frame search its raw z (27.5) was beaten by scores up to 36 elsewhere.
2. **Encoder sweep.** Synthetic LEDs injected into the real clip and re-encoded showed that
   8 Mbps kept only 6-25% of a faint LED's step, colour information was almost entirely lost
   in 4:2:0 compression, and 50 Mbps kept ~75%. Colour is unreliable after compression:
   detect on brightness.
3. **Diagnosis (Phase 1).** The top 50 false hits were all at the 0.71 Hz decoy, on branches
   and edges, with near-perfect cycle-to-cycle consistency: real periodic motion, not
   random noise. "Consistent every cycle" therefore does *not* identify a beacon; waveform
   shape, compactness and lack of correlation with camera motion do.
4. **Ground-truth harness (Phase 2).** Because there was only one real positive, synthetic
   LEDs of known amplitude were injected into real footage along the measured camera
   motion, through the same codec, then detected. This gives detection probability vs
   amplitude at controlled false-alarm rates. The injection was validated against the
   realistic path (a "fast" shortcut was ~1.1x optimistic). This is the single most useful
   tool in the project: it turns one real example into thousands of labelled tests.
5. **Detectors (Phase 3).** A whitened GLS detector with a square-wave shape test and decoy
   calibration made decoy-based thresholds roughly trustworthy (decoys and target within
   ~1-4x instead of 15-50x). A learned classifier (gradient-boosted trees on hand-crafted
   features) did well in cross-validation on injected LEDs.
6. **Held-out test (Phase 4).** On the real LED neither tuned detector ranked it first (2nd
   and 5th), while plain OLS did. Diagnosis: the real LED's waveform was smoothed by the
   phone codec, while training injections had skipped the codec. Retraining with
   codec-matched injections improved the learned model (rank 3) but did not fix it. Lesson:
   **training data must reproduce the real measurement chain**, including the codec.
7. **Machine safety.** Two system crashes were traced to GPU memory spilling into system RAM
   (one operation built an 8 GB temporary copy). Fixes: process data in chunks, cap GPU
   memory per process so overflow becomes a clean error, throttle, and watch every long
   job with a watchdog.
8. **Streaming redesign.** The detector was rebuilt around per-pixel running sums
   (lock-in accumulation, Section 5): one pass over the video, memory independent of
   length, decoding and flow on CPU threads overlapped with GPU work. A 7.5 s clip went from
   ~5 minutes to ~12 s, a 61 s clip takes ~75 s. Two bugs found on the way are instructive:
   the noise estimate must exclude the signal's own power (otherwise strong signals deflate
   themselves), and alignment shortcuts must be validated on the real target.
9. **Night recordings (independent test).** Nine labelled 61 s clips of one scene. The beacon
   was the top whole-frame hit in all seven beacon-on clips, above every decoy maximum; the
   two empty clips had no hit above the decoys. An open frequency scan at each hit showed
   exactly 1.000 or 12.300 Hz with a square-wave harmonic pattern, and mapping positions
   between clips showed every hit was the same object. Two labels were wrong (a "fast" take
   that blinked at 1 Hz, a "none" take with the beacon on); the detector exposed both. At
   12.3 Hz the background score barely exceeded the white-noise limit (~5-7 vs 19-30 at 1 Hz):
   the quiet-frequency principle confirmed on real data.
10. **Learned model on night data.** Plain OLS ranked the beacon first in all six beacon-on
    windows; the learned model in three. A model trained on one daytime scene learned that
    scene. Fixed formulas generalize; learned models need varied data (Section 18).

---

## Part V. Codes and constellations

### 14. Spread codes: making the beacon look like nothing in nature

Clutter is mostly smooth and rhythmic. A beacon that switches in an irregular but known
pattern cannot be imitated by swaying leaves. Three code families are standard:
- **Maximal-length sequences (m-sequences)** are generated by a shift register with
  feedback (Golomb 1967). A length-63 sequence correlates with itself perfectly at zero
  shift and at -1/63 at every other shift, so it is easy to find and hard to confuse.
- **Gold codes** (Gold 1967) are families of sequences with low mutual correlation, so
  several beacons can transmit at once and stay distinguishable (used in GPS).
- **Manchester coding** turns each bit into a transition (1 -> on/off, 0 -> off/on), so there
  is never a long constant stretch and no low-frequency content.

Detecting any periodic code uses **epoch folding** (from pulsar astronomy, Lorimer and
Kramer 2005): per pixel, add each frame's brightness into a bin according to where it falls
in the code's period, then correlate the folded profile with the code at every cyclic
shift. Random codes of the same length serve as decoys.

Measured on a real night clip with injected beacons (FINDINGS, 2026-11-19 simulation entry):
- for codes, the best false hit in the whole scene sat at the random-decoy level, while a
  1 Hz square wave was matched by real clutter at twice that level;
- raw sensitivity: a fast square wave >~ Manchester ~ m-sequence (as predicted from the
  noise spectrum), all detectable from ~1 DN without extra compression;
- **four LEDs blinking one shared code** add coherently and were detected at half the
  per-LED brightness, ~2.5x stronger than four LEDs with four different codes.
Prior systems (UVDAR, AMT) warn that long codes fail when beacon and camera clocks drift
without synchronization; short cyclic codes are safer.

### 15. Pose from a constellation: Perspective-n-Point

Given at least four known 3-D points and where they appear in the image, the camera's
position and orientation relative to them can be solved exactly. This is the
**Perspective-n-Point (PnP)** problem (EPnP: Lepetit et al. 2009; planar case IPPE: Collins
and Bartoli 2014; SQPnP: Terzakis and Lourakis 2020; all in OpenCV `solvePnP`).

What matters is conditioning, how strongly small pixel errors move the answer. A Monte
Carlo study (`detector/experiments/pnp_study.py`) found:
- for a **flat** layout, pose is good only while spacing / height >~ 0.07 (20 cm up to ~3 m);
  beyond that, two nearly equally good solutions exist and the estimate jumps between them;
- **raising one LED off the plane** (about 0.4 x the spacing) fixes it: a 20 cm layout gives
  ~0.8 cm at 3 m and ~1.6 cm at 5 m with no gross failures, consistent with published
  LED-pose systems that require non-coplanar LEDs (Faessler et al. 2014);
- at 9 m no constellation beats a single blob plus the drone's attitude, so far away the
  beacon is a point to centre on, and close up it becomes a pose reference.

### 16. Why the system is staged

Published landing systems (PX4/ArduPilot precision landing, competition teams, LED-marker
pose systems) are staged by range: **acquire** far away (slow, whole-frame, run once),
**track** during descent (small window, every frame, low latency), and **localize** close
up (PnP). Handoffs are gated by a rangefinder's altitude with hysteresis, and losses are
handled by short prediction ("coasting"), bounded retries, and a committed blind final
descent. The most reported failures are **sun glare** and **the last metre** (the pad leaving
the view). The physics above explains why: each range has a different limiting factor
(clutter far away, latency in descent, conditioning and field of view near the ground).

### 16a. Small targets: let gravity carry part of the problem

A pose solver estimates six numbers from a few dots: three for position and three for
orientation. Suppose the dots span only a few centimetres and the camera is more than about
20 spans away. Then two of those numbers become nearly interchangeable: **tilting** the
camera a little and **sliding** it sideways a little move the dots in almost the same way.
The solver cannot separate them. Small pixel errors, or small errors in the target's own
geometry (an LED post leaning by 2 degrees), turn into centimetres of sideways error. This
is called ill-conditioning, and it is a property of the geometry, not of the algorithm.
Lepetit et al. 2009 and Terzakis and Lourakis 2020 show how PnP solvers behave as the
spread of the points shrinks.

The standard remedy is to **remove unknowns that another sensor measures better**. A drone's
IMU knows which way is down to within a fraction of a degree. If tilt comes from the IMU,
only heading and position remain. With the rotation fixed, position follows from a linear
least-squares solve, because each dot gives two linear equations. This "gravity-aided PnP"
is how visual-inertial systems and precision-landing stacks avoid the tilt/shift ambiguity.
Its error then scales with height times the IMU's attitude error, so it shrinks to
millimetres as the drone descends.

The descent study (`detector/experiments/descent_study.py`) adds two more lessons:
- **Identity by geometry works** if the layout is asymmetric. Try every assignment of
  detected dots to LEDs and keep the one with the smallest reprojection error. With five
  dots that is 120 tries, which is trivial for a computer.
- **Calibrate what you build.** Measure the finished board once, in particular where the
  raised LED's tip really is. That removes the largest error source at close range. Model
  the device you made, not the drawing.

### 16b. Powering a small beacon: current, not energy, is the hard limit

Two numbers describe a battery:
- **Capacity**, in mAh: how much charge it stores.
- **Current**: how much it can deliver. Internal resistance limits this, because drawing a
  current I drops the terminal voltage by I x R.

Lithium coin cells such as the CR2032 store plenty of energy, but their internal resistance
is tens of ohms. Their makers therefore recommend only a few milliamps of continuous draw,
while a blinking LED beacon needs tens of milliamps. Cells are rated by **C-rate**: 1C is
the current that would empty the cell in one hour, so a 120 mAh cell at 2C delivers 240 mA.
Li-ion coin cells and small LiPo pouches have far lower internal resistance and are rated
at 1-3C.

Designing the power system is a budget, worked backwards from the requirement:
1. What contrast must the beacon reach at the worst distance, angle and ground
   (section 11)?
2. That contrast fixes the radiant intensity needed toward the camera, in mW/sr.
   Unresolved LEDs add together.
3. The LED's intensity per milliamp gives the peak current. For a Lambertian emitter, that
   is its datasheet radiant flux divided by pi, per mA. The code's duty cycle then gives
   the average current.
4. Add the electronics. A modern Bluetooth LE chip draws about 5 mA only while its radio is
   on, and microamps otherwise. The usable capacity divided by the total average current is
   the run time. The peak current must stay within the cell's rating.

A trap worth remembering: **light from several sources adds in a pixel only if they land in
the same pixel.** Five LEDs spread over 5 cm look like one point to the eye at 9 m. But with
a 1 cm pixel footprint they fall 2-5 pixels apart, so the brightest pixel holds little more
than one LED's share. How much of an LED's light lands in its brightest pixel depends on
the blur spot of the optics (the point-spread function). For a Gaussian blur of 0.8 px it
is about 20%, not the 40% a sharper lens would give. A detector can win some of this back by
summing the demodulated signal over the cluster's footprint, a spatial matched filter. That
gain is real only where the noise in neighbouring pixels is independent, which textured
daylight ground does not fully satisfy. Always check that every model in a chain assumes the
same blur spot and the same field of view: a "worst case" outside the camera's view is not
a case at all.

Two consequences hold in general:
- **An optical filter on the camera is worth as much as a bigger battery.** A bandpass
  filter that blocks sunlight outside the LED's band cuts the LED current needed about
  tenfold.
- **LED efficiency differs by wavelength.** Modern deep-red (660 nm) emitters convert about
  60-75% of electrical power into light, near-infrared ones about 40%. Silicon sensors are
  also usually more sensitive in the red than at 940 nm.

---

## Part VI. Learned models: what training is and when it helps

### 17. What "training" means here

A **learned model** has adjustable parameters set automatically from labelled examples. This
project's model is a **gradient-boosted decision tree ensemble** (Friedman 2001; histogram
variant as in LightGBM, Ke et al. 2017, via scikit-learn): hundreds of small yes/no
flowcharts over ~24 measured features of each candidate spot (harmonic shape, compactness,
motion correlation, brightness...). Training chooses the questions and thresholds that
make the fewest mistakes on examples labelled "beacon" (injected LEDs) or "not" (background
spots). A neural network is the same idea with far more parameters, learning its own
features from pixels.

A fixed formula (the matched filter) has no learned parameters; its shape comes from the
beacon's design. That is why it transferred from day to night unchanged.

### 18. Generalization and the data it needs

A learned model is only as general as its training data. Trained on one daytime scene, the
model learned that scene's brightness and noise, and failed at night. What makes training
data useful:
- **real backgrounds, many of them** (different terrain, lighting, motion), including the
  things that cause false alarms (foliage in wind, sharp edges, shiny surfaces, lights);
- **realistic positives**: synthetic beacons injected into real footage through the real
  codec, with waveforms and amplitudes measured from real recordings;
- **held-out scenes** for testing, never seen in training.
Fully synthetic rendered scenes help little for this problem, because the limiting clutter
is real-world physics that renderers do not reproduce (see the simulation survey in
RESOURCES Section 9; also SynDroneVision, arXiv:2411.05633, on synthetic-to-real gaps).

---

## Part VII. Engineering practice

### 19. Habits that kept the results trustworthy

- **Label measured vs modelled.** The link budget is a model; the night detections are
  measurements. Mixing them misleads.
- **Hold out real positives.** The real LED was never used for training or thresholds;
  when it was used diagnostically, that was recorded.
- **Prefer empirical nulls** (decoys) over assumed distributions.
- **Validate tools against reality**: the injector against real LEDs, the new pipeline
  against the old on a known LED, labels against frequency scans.
- **Look at the data**: montages of false hits, spectra, tracked videos.
- **Report negative results**: the learned model's failures shaped the design as much as the
  successes.
- **Bound resources**: process in chunks, cap GPU memory, run long jobs in the background
  with watchdogs, checkpoint datasets, keep caches outside the repository.

---

## Part VIII. Recreate it yourself: exercises

Work through these with a short video and Python (NumPy, OpenCV). Each builds one idea.

1. **Noise and averaging.** Film a still scene for 10 s. For one pixel, plot its time series
   and compute the standard deviation. Average 4, 16, 64 frames and check that the noise
   falls as sqrt(N). Then check the correlation between consecutive frames: is it zero?
2. **Matched filter on a synthetic blink.** Add a 1 DN square wave at 2 Hz to one pixel of the
   still video. Correlate every pixel with the square wave at 20 phases. Is the brightest
   pixel the injected one? Lower the amplitude until it fails; compare with sqrt(N).
3. **Decoys.** Repeat at frequencies with no injected signal (e.g. 1.37 and 1.71 Hz). Use the
   highest decoy score as your threshold. How often does a real-scene pixel beat it?
4. **Register a hand-held clip.** Detect ORB features, match to a middle frame, fit a
   homography with RANSAC (`cv2.findHomography`), warp, and watch the stabilized video.
   Then add `cv2.DISOpticalFlow` and compare the shimmer at edges.
5. **Spectra.** For a few pixels on grass, an edge and a branch, compute the power spectrum
   of the stabilized time series. Where is the power? Where would you put a beacon?
6. **Codec in the loop.** Inject a blinking dot at 1 Hz and at 12 Hz, re-encode with
   `libx264` at 8 Mbps and with MJPEG, and measure how much of the step survives.
7. **Codes.** Generate a length-31 m-sequence with a shift register, check its
   autocorrelation, fold a synthetic coded blink at its period and correlate.
8. **PnP.** Place 4-5 virtual LEDs, project them with a pinhole model, add 0.2 px noise,
   solve with `cv2.solvePnP`, and plot the position error against height for a flat and a
   raised layout.

---

## Glossary

- **DN (digital number):** a pixel's raw value (0-255 in 8-bit video).
- **SNR:** signal-to-noise ratio; how many noise units the signal spans.
- **z-score:** a score expressed in standard deviations of its noise.
- **Matched filter:** correlation with the expected signal shape.
- **Lock-in detection:** measuring a known-frequency signal by multiplying with sine/cosine
  references and averaging.
- **Epoch folding:** summing a time series modulo a known period to build its average shape.
- **Coloured / red noise:** noise with more power at some frequencies (red: low ones).
- **Whitening / GLS:** weighting by inverse noise power so all frequencies count equally.
- **Decoy / empirical null:** the same test run where no signal can exist, to measure chance.
- **CFAR:** setting thresholds from the locally measured noise to fix the false-alarm rate.
- **Pd, FA/Mpx.s, ROC:** detection probability, false alarms per megapixel-second, and the
  curve of one against the other.
- **Homography:** a 3 x 3 matrix mapping one view of a plane to another.
- **RANSAC:** robust model fitting that ignores outliers.
- **Optical flow:** per-pixel motion between images.
- **GOP / keyframe / P-frame:** structure of inter-frame video coding.
- **m-sequence / Gold code / Manchester code:** binary code families for detection and
  identification.
- **PnP:** solving camera pose from known 3-D points and their image positions.
- **Global / rolling shutter:** all rows exposed together vs one after another.

## A short reading path

1. Turin (1960), matched filters; then Kay (1998), Vol. II, Chapters 1-4.
2. Scofield (1994), lock-in amplifiers.
3. Richards (2014), the CFAR chapter.
4. Hartley and Zisserman (2004), Chapters 2 and 4 (projective geometry, homography
   estimation); Fischler and Bolles (1981), RANSAC.
5. Kroeger et al. (2016), DIS optical flow.
6. Wiegand et al. (2003), H.264 overview; Wallace (1992), JPEG.
7. Golomb (1967) or any spread-spectrum text, for m-sequences; Gold (1967).
8. Lepetit et al. (2009), EPnP; Collins and Bartoli (2014), IPPE.
9. Faessler et al. (2014); the UVDAR papers (arXiv:2302.04770) and AMT (arXiv:2502.01172).
10. PX4 and ArduPilot precision-landing documentation, for staged landing logic in practice.

Full citations and links: `docs/RESOURCES.md`. Measured results behind every number above:
`FINDINGS.md`.
