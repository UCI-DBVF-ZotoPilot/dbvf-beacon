# Resources and process log

Every resource this project has drawn on, what it was used for, and the broad method
followed so far. Companion to `docs/LEARNING.md` (which teaches the ideas) and
`FINDINGS.md` (which records the measured results). Last updated 2026-11-19.

## 1. The broad process (how the work has been organized)

The project has followed a loop that is standard in experimental engineering:
**reproduce, diagnose, build ground truth, improve, test on held-out data, then decide.**

| Phase | What was done | Method in one line |
| --- | --- | --- |
| 0. Baseline | First detection of a real red LED in a hand-held phone clip; encoder sweep; daylight link budget | Register frames, per-pixel matched filter; inject synthetic LEDs through real codecs; radiometric model |
| 1. Diagnosis | Why false hits beat the LED in a blind search | Profile the top false hits (where, what frequency, what waveform shape); compare the statistic to its theoretical null; measure noise spectra |
| 2. Ground truth | Evaluation harness | Inject LEDs of known amplitude into real footage along the measured camera motion; measure detection probability vs false-alarm rate |
| 3. Detectors | A whitened statistical detector and a small learned classifier | Generalized least squares with a per-pixel noise spectrum, decoy calibration; gradient-boosted trees on hand-made features |
| 4. Held-out test | Score both on the real LED, which was never used for training | Whole-frame rank, margin, calibrated false-alarm rate, seconds of video needed |
| 5. Hardware decision | IR vs visible beacon for the target camera | Decision matrix over physics (spectra, quantum efficiency) and practical criteria, with stated conditions |
| Safety | Two machine crashes traced to GPU memory spilling into RAM | Find the allocation, chunk it, cap GPU memory, throttle, watchdog |
| Efficiency | One-pass streaming detector | Replace the stored video stack by per-pixel running sums (lock-in accumulation) |
| Real data | Nine labelled night recordings | Blind detection, open frequency scan at each hit, cross-clip position mapping to verify labels |
| Simulation | Coded beacons, constellations, close-range pose, codecs | Injection into real footage with codecs in the loop; Monte Carlo PnP; literature review by research agents |

Working principles applied throughout:
- **Measure before modelling**, and label every number as measured or modelled.
- **Hold out the real positives.** Tune on synthetic or background data; test on real data.
- **Empirical nulls.** Judge a score against what the same video produces where no beacon
  can be (decoy frequencies, random codes), not against a textbook distribution.
- **Simplest adequate method first**; add complexity only when a measured failure demands it.
- **Look at the data**: crops, montages, spectra and tracked videos catch errors that
  summary numbers hide (mislabelled clips were found this way).
- **Protect the machine and the data**: bounded memory, background jobs with watchdogs,
  checkpoints, caches outside the repo.

## 2. Signal detection and statistics

| Resource | Used for |
| --- | --- |
| G. L. Turin, "An introduction to matched filters", IRE Trans. Information Theory 6(3), 1960 | Matched-filter principle (correlate with the known waveform) |
| S. M. Kay, *Fundamentals of Statistical Signal Processing, Vol. II: Detection Theory*, Prentice Hall 1998 | Detection in coloured noise, generalized likelihood ratio, false-alarm control |
| M. A. Richards, *Fundamentals of Radar Signal Processing*, McGraw-Hill (2nd ed. 2014) | CFAR (constant false-alarm rate) normalization; used for the `olsn` score |
| J. H. Scofield, "Frequency-domain description of a lock-in amplifier", Am. J. Phys. 62, 129 (1994) | Lock-in detection, the basis of the per-pixel accumulators |
| P. D. Welch, "The use of FFT for the estimation of power spectra", IEEE Trans. Audio Electroacoust. 15, 1967 | Noise spectrum estimation (Welch segments) |
| D. R. Lorimer, M. Kramer, *Handbook of Pulsar Astronomy*, Cambridge 2005 | Epoch folding (fold a signal at a known period), used in `fold_detect.py` |
| Clopper & Pearson, Biometrika 26, 1934 | Confidence bounds on detection rates from few trials |
| Quadrature lock-in imaging, arXiv:2105.08524 | Per-pixel lock-in on camera frames with GPU processing |
| IR small-target detection: SPIE 3-D spatiotemporal filtering + Viterbi TBD ([link](https://remotesensing.spiedigitallibrary.org/conference-proceedings-of-spie/1305/0000/Adaptive-three-dimensional-spatio-temporal-filtering-techniques-for-infrared-clutter/10.1117/12.2321787.full)); arXiv:2405.09054 | Track-before-detect: integrate before deciding when targets are faint |

## 3. Cameras, sensors, codecs

| Resource | Used for |
| --- | --- |
| R. Hartley, A. Zisserman, *Multiple View Geometry in Computer Vision*, 2nd ed., Cambridge 2004 | Pinhole model, homographies, PnP background |
| OmniVision OV9281 / Arducam B0332 product information | Target camera: mono, global shutter, MJPEG 100 fps, 70 deg HFOV |
| A. Foi et al., "Practical Poissonian-Gaussian noise modeling", IEEE TIP 2008 | Sensor noise model (simulation research) |
| EMVA 1288 standard (camera characterization) | Gain, dark noise, DSNU/PRNU terms |
| T. Wiegand et al., "Overview of the H.264/AVC video coding standard", IEEE TCSVT 13(7), 2003 | Why inter-frame (P-frame) coding smooths fast blinking |
| G. K. Wallace, "The JPEG still picture compression standard", IEEE Trans. Consumer Electronics 38(1), 1992 | MJPEG = intra-only JPEG per frame |
| x264 MB-tree paper; H.264 dead-zone/skip patents (US7620103, US9781418); I-frame pulsing (US7327785) | Codec mechanisms cited by the simulation research |
| H.264 point-target SNR study, Springer s11760-021-01970-x | Codec smoothing of small targets |
| Rolling-shutter OCC models: Northumbria simplified RS model; MDPI Appl. Sci. 8(12):2527 | Row-dependent exposure timing, flicker aliasing |
| PyAV (FFmpeg bindings) and FFmpeg encoders libx264, h264_nvenc, mjpeg | Decoding, re-encoding experiments |

## 4. Registration and motion

| Resource | Used for |
| --- | --- |
| E. Rublee et al., "ORB: an efficient alternative to SIFT or SURF", ICCV 2011 | Feature detection/description for frame alignment |
| M. A. Fischler, R. C. Bolles, "Random sample consensus", Comm. ACM 24(6), 1981 | Robust homography fitting (RANSAC) |
| D. Barath et al., "MAGSAC", CVPR 2019 (OpenCV USAC) | Alternative robust estimator tried |
| B. D. Lucas, T. Kanade, "An iterative image registration technique", IJCAI 1981 | Local alignment (tile shifts, misregistration features) |
| T. Kroeger et al., "Fast Optical Flow using Dense Inverse Search", ECCV 2016 | DIS optical flow, the residual alignment that made the LED clean |
| G. Potje et al., "XFeat", CVPR 2024 (arXiv:2404.19174) | Candidate faster learned matcher (not adopted yet) |
| Kornia RANSAC docs; PyTorch forum on Kornia vs OpenCV RANSAC | Why RANSAC stayed on CPU |
| torchcodec CUDA decoding docs | Why GPU decoding was not needed at 720p |

## 5. Machine learning

| Resource | Used for |
| --- | --- |
| J. H. Friedman, "Greedy function approximation: a gradient boosting machine", Annals of Statistics 29(5), 2001 | Gradient boosting |
| G. Ke et al., "LightGBM", NeurIPS 2017; scikit-learn `HistGradientBoostingClassifier` docs | Histogram gradient boosting used for the learned detector |
| SynDroneVision arXiv:2411.05633; arXiv:2411.09077; arXiv:2112.12252 | Synthetic-to-real gap and domain randomization |

## 6. Beacon coding

| Resource | Used for |
| --- | --- |
| S. W. Golomb, *Shift Register Sequences*, 1967 (rev. 1982) | Maximal-length (m-) sequences |
| R. Gold, "Optimal binary sequences for spread spectrum multiplexing", IEEE Trans. IT 13(4), 1967 | Gold codes (several near-orthogonal codes) |
| Manchester coding (IEEE 802.3 Ethernet physical layer) | Transition in every bit, no DC content |
| IEEE Access DFT LED identification (DOAJ 54d4f3c7810745dd91f6fbae48aef401); FFT MIMO-OCC (DOAJ cdf4a315e14343dab151c3b63d733006) | Frequency-domain LED identification in optical camera communication |
| Event-camera smart beacons, arXiv:2208.01710 | Alternative sensor for blinking beacons |
| OCC exposure-as-matched-filter, arXiv:2602.08474; Dalgic et al. 2022 (TU Delft) | Symbol length vs exposure |

## 7. Pose estimation and landing systems

| Resource | Used for |
| --- | --- |
| V. Lepetit, F. Moreno-Noguer, P. Fua, "EPnP", IJCV 81, 2009 | Perspective-n-Point background |
| T. Collins, A. Bartoli, "Infinitesimal Plane-based Pose Estimation (IPPE)", IJCV 109, 2014 | Planar PnP and its two-solution ambiguity |
| G. Terzakis, M. Lourakis, "SQPnP", ECCV 2020 | PnP for non-planar layouts (raised LED) |
| OpenCV `solvePnP` / `solvePnPGeneric` docs | Implementation |
| M. Faessler et al., "A Monocular Pose Estimation System based on Infrared LEDs", ICRA 2014; github uzh-rpg/rpg_monocular_pose_estimator | Non-coplanar LED constellations, brute-force correspondence then ROI tracking |
| UVDAR: github ctu-mrs/uvdar; arXiv:2302.04770; UVDAR thesis chapter (vitpetrik.github.io) | Blinking UV markers, sequence decoding, clock-slip limits |
| T. Lakemann et al., AMT, arXiv:2502.01172; github TimLakemann/ami | Tracking blinking markers that move |
| PX4 precision landing docs; ArduPilot precision landing (IR-LOCK, UAVLAS) docs and forums | Staged search/approach/descend logic; field failure reports |
| A. Keipour et al., arXiv:2104.01272 | Staged visual landing; sun-glare failures |
| Catamaran landing, PMC8840397 | Last-metre field-of-view failures |
| WhyCon/WhyCode, arXiv:1709.04981 | Detection range vs identification range |
| Recursive/fractal ArUco, arXiv:2607.13830 | Nested markers |
| AIRA, arXiv:2407.05619 | IR beacon homing with bandpass filters |
| NimbRo MBZIRC arXiv:1811.05471; Baca et al. J. Field Robotics doi:10.1002/rob.21858 | Competition landing systems |

## 7b. Compact beacons and centroid precision (research agent, 2026-11-19)

| Resource | Used for |
| --- | --- |
| IR-LOCK MarkOne V2 detection characteristics (spec PDF) and IR-LOCK Beacon product page | Size and behaviour of a commercial single-point IR landing beacon |
| NASA AVGS reports (NTRS 20070031883, 20040071015) | Long-/short-range targets with handoff; docking accuracy |
| Meta developer blog on Constellation tracking | Many-LED constellations for close-range pose |
| Wynn & McLain / nested ArUco landing, arXiv:2309.08769 | Nested markers for descending precision |
| Centroid estimation near the Cramer-Rao bound, arXiv:2307.09557 | Sub-pixel centroid precision limits |
| Schweighofer & Pinz, "Robust pose estimation from a planar target", TPAMI 28(12), 2006 | Two-minima ambiguity of planar targets |
| OSRAM SFH 4716AS, SFH 4726AS, SFH 4053 datasheets; Vishay VSMY1850; OSLON SSL 150 deep red | LED part shortlist |
| OmniVision OV9281 product brief | Sensor specifications |

## 8. Hardware, optics, safety, vibration

| Resource | Used for |
| --- | --- |
| IEC 62471 (photobiological safety of lamps) | Eye-safety limits for IR/visible LEDs |
| ams OSRAM OSLON IR datasheets (e.g. SFH 41747B) and IRED brochure | Radiant intensity of 850/940 nm emitters |
| Commonlands M12 bandpass filters (CBP660/850/940) | Filter availability and price |
| A. Miraliakbari, M. Hahn, J. Engels, "Vibrations of a Gyrocopter – an analysis using IMUs", ISPRS Archives XXXIX-B1, 2012 | Example airframe vibration spectrum (12 Hz rotor line on a gyrocopter) |
| ArduPilot IMU batch sampling docs | How to measure the drone's own vibration spectrum |
| Espressif ESP-IDF v6.1 docs: LEDC (PWM), esp_timer, NVS | Beacon firmware v2 (crystal timing, PWM dimming, button modes) |
| ESP-IDF v6.1 RMT TX driver (`driver/rmt_tx.h`, loop mode, carrier) and NimBLE examples (`examples/bluetooth/ble_get_started/nimble/NimBLE_GATT_Server`) | Firmware v3: hardware-timed multi-LED codes, per-LED dimming, BLE control |
| Nordic nRF Connect (mobile app) | Generic BLE client to send beacon commands |

## 8b. Beacon PCB v0.3 parts research (2026-11-19, web search; see device/hardware/BEACON_PCB_v0.3.md)

| Resource | Used for |
| --- | --- |
| Nordic nRF54L15 product page and DevZone blog "Next-level nRF54L Series: cutting power consumption even further"; Nordic nRF54L15 module list (Insight SiP ISP2454, Raytac, MinewSemi ME54BS61) | Radio current (TX 4.8 mA, RX 3.4 mA), sleep currents, module sizes |
| Nordic DevZone threads on nRF54L15 GRTC/DPPI/GPIOTE and PWM; Nordic Academy low-power course | How hardware-timed LED patterns are generated on nRF54L |
| Seeed XIAO nRF54L15 (Nordic news, CNX Software, Zephyr board docs, Seeed wiki) | Prototype carrier: 21 x 17.8 mm, Li-ion charger, castellated |
| Raytac MDBT42Q datasheet (Adafruit / Mouser mirrors) | nRF52832 module size (16 x 10 x 2.2 mm) and certifications |
| Silicon Labs BGM220S datasheet | 6 x 6 mm EFR32BG22 module currents |
| esp32.com forum threads on ESP32-C3/H2 BLE light-sleep current | Measured ESP32 BLE standby currents (~1 mA) vs datasheet |
| ams OSRAM product pages: OSLON P1616 SFH 4180S, Chip LED SFH 4053/4043, OSLON SSL 150 / SSL 80 hyper red; Mouser "ams OSRAM Optimal Hyper Red & Far Red" | LED intensity per mA, beam angles, lifecycle status |
| Vishay VSMY5940X01 / VSMY1940X01 datasheets | Active 0805 940 nm emitters (13 mW/sr at 100 mA, +/-60 deg) |
| Samsung LH351H 660 nm datasheet | Alternative 660 nm hyper-red emitter |
| Commonlands CBP940, CBP941, CDB941 dual-band filter pages | Filter options for 940 nm (and visible+940) on M12 lenses |
| OmniVision OV9281 product brief v1.4 | 850 vs 940 nm sensitivity (13000 vs 6500); visible QE not published |
| Energizer CR2032 datasheet and lithium coin handbook; EEMB and Duracell CR2032 sheets; embeddedcomputing.com "CR2032 maximum current capacity" | Coin-cell current limits (~3 mA continuous, 15-20 mA pulse) |
| Varta CoinPower CP1654 A3 datasheet / listings | Li-ion coin cell: 120 mAh, 16.1 x 5.4 mm, ~2C continuous |
| LiPo 401020 / 402030 seller listings (EEMB and others) | Small pouch cell sizes and C-ratings (unverified seller data) |

**Verification agents (2026-11-19, second pass):**
- ams OSRAM OSLON SSL 120 GH CSSPM1.24 product page and DigiKey listing: the active
  660 nm LED. The OSLON Optimal is discontinued, and Samsung LH351H is obsolete.
- Cree XP-E2 Photo Red (DigiKey).
- AOS AO3400A datasheet.
- Commonlands 660 nm bandpass (25 nm threaded, 30 nm disc).
- Seeed XIAO nRF54L15 V1.2 schematic: SGM40567 charger at 200 mA, TPS628438 600 mA buck,
  TPS2116 power mux, no battery protection.
- Seeed wiki: KiCad footprints and symbols; a pinout change for boards made after
  August 2026.
- Zephyr board docs for `xiao_nrf54l15`.
- Varta CP1654 A3 datasheet and charging document: 60 mA standard charge; must be used with
  external protection.
- Adafruit #2750 and #1317 protected LiPos.
- JLCPCB assembly pricing; OSH Park pricing.
- Arducam OV9281 module page: 650 nm IR-cut fitted on many versions.
- OmniVision OV9281 and OV9282 product briefs: no visible QE curve published.

**Learning path for PCB design and electronics** (verified by an agent; YouTube lengths not
checked):
1. Fundamentals:
   - *Lessons in Electric Circuits*, T. Kuphaldt (allaboutcircuits.com/textbook);
   - MIT OCW 6.002 *Circuits and Electronics* (A. Agarwal, 2007);
   - Battery University BU-304a, Li-ion safety.
2. KiCad:
   - DigiKey *KiCad 9.0 – Getting Started*, 7 parts, 2025
     (youtube.com/playlist?list=PLEBQazB0HUyQ5YJSdCBb79orXaR3Uk5vm);
   - official *Getting Started in KiCad* (docs.kicad.org/9.0/en/getting_started_in_kicad/).
3. Module carrier boards:
   - Phil's Lab #29, *KiCad RP2040 Module Carrier Board Design*;
   - Seeed XIAO nRF54L15 wiki (footprints, schematic);
   - Espressif PCB layout guidelines for antenna keep-out.
4. Ordering: JLCPCB help, *How to Generate Gerber and Drill Files From KiCad 9*.
5. Soldering:
   - SparkFun *How to Solder: Castellated Mounting Holes*;
   - DigiKey Maker.io *How to Solder Surface Mount Components Using Common Tools*;
   - EEVblog #186 and #997.
6. Firmware: Nordic DevAcademy *nRF Connect SDK Fundamentals* and *Bluetooth Low Energy
   Fundamentals* (free; nRF54L15 supported).

Process for the PCB v0.3 decision (2026-11-19):
1. A full-descent Monte Carlo of the exact layout, with identity by geometry and realistic
   error sources, ablating one error source at a time to find what dominates.
2. A power budget chained from the daylight contrast model to LED current, MCU current and
   cell ratings.
3. Parts chosen by that budget, with every rating traced to a datasheet or marked
   unverified.

## 9. Simulation tools surveyed (research agent, 2026-11-19)

Blender Cycles / BlenderProc (rolling shutter and motion blur docs), NVIDIA Isaac Sim RTX
sensors (exposure is instantaneous), Project AirSim / Colosseum, Gazebo Harmonic + PX4 SITL
(precision landing sim is Gazebo-Classic IR-LOCK only), Flightmare, Mitsuba 3. Conclusion:
real-footage injection with the codec in the loop plus an analytic constellation model.
Background datasets checked: Semantic Drone Dataset (TU Graz, non-commercial), VisDrone
(licence inconsistent across mirrors), Autoland (synthetic, non-commercial).

- Android `MediaCodec` / `MediaFormat` (KEY_VIDEO_QP_MAX, BITRATE_MODE_CQ, KEY_I_FRAME_INTERVAL) and Camera2 `CaptureRequest` (NOISE_REDUCTION_MODE, EDGE_MODE, VIDEO_STABILIZATION, OIS) reference pages: the encoder and ISP controls requested in the ProtoCam handoff (`docs/history/prompts/protocam-handoff-beacon-capture.md`).
- Android BLE (`BluetoothLeScanner`, `BluetoothGatt`, Android 12 Bluetooth permissions): basis for the requested ProtoCam to ESP32 beacon bridge.

## 10. Software used

Python 3.14, NumPy, SciPy, PyTorch (CUDA 13.0 build), OpenCV 5, PyAV/FFmpeg, scikit-learn,
matplotlib; ESP-IDF v6.1; ProtoCam (Android recorder); Git Bash / PowerShell on Windows 11.
