# Beacon PCB v0.3: decisions to take into KiCad (2026-11-19, revised after verification)

This is the validation pack for a self-designed, battery-powered, single-PCB beacon. It fixes
the geometry (template v0.2.1, `device/hardware/beacon_layout_v0.2.json`) and chooses the LED, radio
chip, battery and camera filter from the evidence.

**Everything is modelled; nothing has been built or measured.** Scripts:
`detector/experiments/descent_study.py`, `detector/experiments/power_budget.py`. Parts list:
`device/hardware/BOM_v0.3.md`.

**Revision note.** Four verification agents checked the first version. The changes:
- The five LEDs do *not* add up fully at 9 m: they are 2-5.5 px apart.
- The "9 m to the side" worst case was outside the camera's view.
- Attitude error is now drawn per axis, which is about 2× larger than the first version.
- The rangefinder now sees sloped ground.
- The OSLON Optimal and Samsung LH351H LEDs are discontinued or obsolete.
- The XIAO charges at a fixed 200 mA and has no battery protection, which rules out the
  CP1654 coin cell.
- Many OV9281 modules ship with a 650 nm IR-cut filter.

The numbers below are the corrected ones.

## 1. Localization with this layout (modelled)

`descent_study.py` runs 300 trials per height, from 9 m to 0.15 m. What it includes:
- LED identity found from geometry alone (best of 120 assignments).
- Camera calibration error.
- Board manufacturing error: placement, post height and post tilt.
- Sloped ground.
- IMU attitude error, per axis.
- A rangefinder that hits the sloped ground.
- Motion blur, defocus and exposure control.

| Scenario | Attitude per axis | Post tilt | Slope | Centroid noise | Rangefinder | Speed |
| --- | --- | --- | --- | --- | --- | --- |
| Nominal | 0.5° | 2° | 5° | 0.07 px | 1% + 2 cm | 0.3 m/s |
| Pessimistic | 1.5° | 5° | 10° | 0.21 px | 3% + 5 cm | 0.8 m/s |

**Position relative to gravity** is where the drone ends up if it descends straight down.
It is lateral error in cm, median [95th percentile], using gravity-aided PnP below 3 m and
the cluster blob plus rangefinder above. Yaw is relative to the beacon, from PnP.

| Height | Nominal lateral | Pessimistic lateral | Yaw nominal, median [p95] | Yaw pessimistic, median [p95] |
| --- | --- | --- | --- | --- |
| 9 m | 11 [23] | 29 [72] | - | - |
| 5 m | 6.6 [14] | 17 [38] | - | - |
| 3 m | 3.0 [6.8] | 9.4 [18] | 0.28° [0.71] | 0.86° [2.4] |
| 2 m | 2.2 [4.4] | 6.4 [13] | 0.18° [0.60] | 0.48° [1.7] |
| 1.5 m | 1.6 [3.3] | 4.9 [9.8] | 0.14° [0.43] | 0.43° [1.7] |
| 1 m | 1.1 [2.2] | 3.1 [6.7] | 0.11° [0.43] | 0.35° [1.4] |
| 0.5 m | 0.53 [1.1] | 1.7 [3.3] | 0.09° [0.44] | 0.33° [1.2] |
| 0.3 m | 0.34 [0.64] | 1.0 [2.1] | 0.09° [0.36] | 0.25° [1.1] |
| 0.15 m | 0.14 [0.32] | 0.45 [0.92] | 0.08° [0.34] | 0.23° [1.3] |

**Position relative to the beacon's own surface** with a calibrated board (unaided PnP) is
much better close in. Pessimistic: 0.50 [0.96] cm at 0.5 m and 0.07 [0.14] cm at 0.15 m.
It is not limited by the IMU. The two frames differ by height × tan(slope), which goes to
zero at touchdown.

What this shows (modelled):
- **No LED was misidentified (0%) in any run.** This holds only for clean, separated dots
  with no extra or missing blobs; clutter blobs were not modelled.
- **About 1 cm relative to gravity is reached below about 1 m (nominal) and about 0.3 m
  (pessimistic).** At touchdown it is a few millimetres. Below about 1.5 m the limit is the
  drone's attitude accuracy, at about h × tan(attitude error), not the beacon. So the
  drone's IMU spec matters as much as the board.
- **Yaw is within 1-2°** wherever the dots resolve (below about 3 m). The 95th percentile is
  0.7° nominal; pessimistic it is 2.4° at 3 m and 1.4° or less below 1 m.
- **The far stage (9 m → 3 m) gives 11-29 cm median.** That is enough to steer toward the
  beacon; position improves in proportion to height as the drone descends.
- **Unaided 6-DoF PnP on a 5 cm target is fragile.** Tilt and sideways shift trade off, and
  board errors dominate. So fuse the IMU's tilt (gravity-aided PnP) and measure each built
  board once.

## 2. LED colour and camera filter: 660 nm, with a 660 nm bandpass on the camera

`power_budget.py` reuses the daylight contrast model (sun spectrum, four grounds,
monochrome OV9281 quantum efficiency) and now renders the five-LED cluster to find its
brightest pixel. With an optical blur of σ = 0.8 px at 11.2 m, the brightest pixel holds
0.28 of one LED's light, against 0.20 for a single LED. The old model assumed 2.0.

**Design case:** contrast C = 1, about 3× the detection threshold. The drone is at 9.1 m
altitude and 6.4 m lateral (the edge of the 70° view), on the worst ground, in full sun.

| Camera setup | LED current per LED (OSLON SSL 120) | Total peak current |
| --- | --- | --- |
| **660 nm LED + 660/30 bandpass** | **6.8 mA** | **34 mA** |
| 660 nm, no IR-cut, no filter | 79 mA | 394 mA |
| 660 nm, with the stock 650 nm IR-cut | 163 mA | 816 mA |
| ~625 nm red with the stock IR-cut (part not verified) | ~52 mA | ~260 mA |
| 940 nm + 940 bandpass | 16-51 mA | 78-256 mA |
| 940 nm, no filter | 370-1200 mA | 1.9-6 A |

Sensitivity of these numbers:
- **Sharper lens** (σ = 0.5 px): about 0.6×.
- **A detector that pools the signal over the cluster** (spatial matched filter): about
  0.3×. This is an upper bound, because daylight ground texture is not independent noise.
- **Bare detection threshold** (C = 0.3): 0.3×.

Decision:
1. **Fit a 660 nm bandpass filter to the drone camera.** It is a 30 nm disc (about $12)
   glued behind an M12 lens. It cuts the LED current about 12×, which makes every battery
   and driver problem disappear.
   - The mono camera still gives a usable image in daylight, filtered to a red band, with
     longer exposure or more gain. So it is not "blind".
   - It also removes most ground clutter and near-infrared vegetation brightness.
2. **Buy an OV9281 without an IR-cut filter,** or one where the lens and filter can be
   swapped. A 650 nm IR-cut removes about 70% of a 660 nm LED.
3. **Drive the LEDs at about 20 mA each (68 Ω from 3.3 V).** With the filter that gives
   C ≈ 3 at the edge of the view. Without a filter it is about C ≈ 0.25 at the edge (more
   overhead). A resistor swap (22 Ω, about 60 mA) is the no-filter fallback.
4. 660 nm is visible and eye-safe. IR needs a 940 bandpass and still needs more current
   than red with its own filter. Use IR only if the beacon must be invisible.

**LED part:** ams OSRAM **OSLON SSL 120 hyper red, GH CSSPM1.24** (3.0 × 3.0 mm, 120°,
active).
- Alternative: Cree XP-E2 Photo Red (3.45 × 3.45 mm).
- Both have pads underneath, so solder them with a hot plate, hot air or JLC assembly.
- At 20 mA each LED gives about 40 mW, so no heatsinking is needed.

## 3. Radio chip: Seeed XIAO ESP32-C6 (decided 2026-11-19)

**The user chose the XIAO ESP32-C6.** The beacon is switched on shortly before use and lit
for under 2 hours, so the nRF54L15's months of standby are not needed. The ESP32-C6 keeps
the ESP-IDF toolchain that firmware v3 already uses, and costs about half as much.

| Item | XIAO ESP32-C6 |
| --- | --- |
| Part | Seeed 113991254; DigiKey 1597-113991254-ND (~$5.38; regional stock varies, up to 32-week lead time); also the Seeed store and The Pi Hut |
| Size | 21 × 17.8 mm, the same XIAO footprint (Seeed KiCad library) |
| Charger | 100 mA onboard (Seeed table), within the 350 mAh cell's limit; a full charge takes about 3.5-4 h |
| Battery protection on the board | not checked: use a protected cell (Adafruit #4237 / #2750) |
| Bluetooth | 5.x LE with NimBLE (v3's GATT service 0xFFB0/1/2 carries over); coded PHY; up to ~+20 dBm |
| Currents (Seeed table, board level) | deep sleep ~15 µA; light sleep ~2.5 mA; modem sleep ~30 mA |
| Lit time (LEDs ~50 mA + chip) | ~3.7-5.3 h on 350 mAh (more than 2 h needed) |
| Standby with Bluetooth on | ~4-5 days; deep sleep with button wake ~2 years in theory (self-discharge limits it) |
| LED timing | 2 RMT TX channels (v): one carries the shared code. LEDC: 6 PWM channels on any GPIO, for per-LED dimming. The LED pattern is hardware-timed, unaffected by the radio. |
| Firmware | ESP-IDF v6.1 (already installed), target `esp32c6`. Port v3: one RMT channel per LED becomes one RMT code channel gated with LEDC dimming. Codes, modes, BLE commands and NVS carry over. |

**Pins (Seeed wiki mapping; verify against the Seeed schematic before layout):**

| XIAO pin | GPIO | Use |
| --- | --- | --- |
| D0 | 0 | LED A |
| D1 | 1 | LED B |
| D2 | 2 | LED C |
| D3 | 21 | LED D |
| D4 | 22 | LED E (raised) |

- None of these are ESP32-C6 strapping pins (GPIO8, 9, 15).
- D4 is the default I2C SDA, which this board does not use.
- GPIO3 powers the RF antenna switch (Seeed), so do not use it.
- The battery pads are on the module's underside, as on all XIAOs: the carrier board needs
  matching pads.

The nRF54L15 notes below are kept for reference.

What the XIAO nRF54L15 V1.2 schematic shows (reference only):

| Function | Part | Detail |
| --- | --- | --- |
| Charger | SGM40567 | fixed 200 mA |
| 3.3 V rail | TPS628438 buck | 600 mA |
| Power path | TPS2116 mux | switches between USB and battery |
| Battery protection | none | - |
| Antenna | ceramic | plus an IPEX connector |

Other facts:
- Board name in Zephyr and the nRF Connect SDK: `xiao_nrf54l15/nrf54l15/cpuapp`. Zephyr
  marks it "not actively maintained".
- PWM reportedly works only on port-1 pins: D0-D5 (P1.04-P1.07, P1.10, P1.11). That is six
  pins, enough for the five LEDs.
- At 25 chips/s, timer-driven GPIO would also be accurate enough. PWM is only needed for
  dimming.
- (nRF54L15 pin plan: D0-D4 for LEDs A-E.)
- Battery pads are on the module's underside, so the carrier board needs matching pads.
- **Seeed changed the pinout for boards made after August 2026** (3V3/GND swapped with
  SWD pins on the back). Check your board revision against the footprint.

**Full comparison with the XIAO ESP32 boards (same 21 × 17.8 mm XIAO footprint).**

Battery figures assume the 350 mAh LiPo with 80% usable and the LEDs at 50 mA average.
(v) means a figure from a forum post or a single listing, so verify it before relying on it.

| | XIAO nRF54L15 | XIAO ESP32-C6 | XIAO ESP32-C3 |
| --- | --- | --- | --- |
| Price (Seeed) | $9.90 | ~$5.20 | ~$5 |
| Bluetooth version | 6.0 (Channel Sounding) | 5.3 (v) | 5.0 |
| Long-range coded PHY | yes | yes | yes |
| Max TX power | +8 dBm | ~+20 dBm (v) | +20 dBm (datasheet v2.3) |
| RX sensitivity, 1 Mbps | -96 dBm | not found | not found |
| RX sensitivity, 125 kbps coded | -102 to -106 dBm (module data) | -106 dBm | -105 dBm |
| Radio current, 0 dBm | TX 4.8 mA, RX 3.4 mA | tens of mA (v; not in snippets) | ~80 mA radio active (forum, v) |
| Waiting with Bluetooth advertising, board | ~10-15 µA (chip 0.7-2.9 µA sleep) | light sleep ~2.5 mA (Seeed table) | light sleep ~3 mA (Seeed table) |
| Deep sleep (no Bluetooth; button wake only) | 0.6 µA chip System OFF | ~15 µA | ~44 µA |
| Lit time with LEDs on, BLE connected | ~5.5 h | ~3.7-5.3 h (modem vs light sleep) | ~3.5-5.2 h |
| Standby on one charge, advertising | months (self-discharge limits it) | ~4-5 days | ~4 days |
| Charger current (onboard) | 200 mA fixed | 100 mA | 350 mA in Seeed's table, 50-100 mA in launch coverage (conflict, v) |
| Battery protection on board | none | (v) | (v) |
| Hardware LED timing | PWM (EasyDMA sequences), reportedly only on 6 P1 pins (D0-D5) | RMT 2 TX channels (v) + LEDC 6 PWM channels on any pin | same as C6 |
| Firmware | nRF Connect SDK / Zephyr: rewrite of v3 | ESP-IDF: v3 logic ports; one RMT channel drives the shared code, LEDC dims (v3 used one RMT channel per LED) | same as C6 |
| Board support | Zephyr marks it "not actively maintained" | Espressif-maintained ESP-IDF | same |
| Extras | smallest final modules (6 × 6 mm) | Wi-Fi 6, 802.15.4 | Wi-Fi 4 |

**Bluetooth timing.** This is set by the Bluetooth protocol, not the chip, so it is the same
for all three:

| Timing | Range | Note |
| --- | --- | --- |
| Advertising interval | 20 ms to 10.24 s | the beacon is found within about one interval; 100 ms to 1 s is typical |
| Connection setup | ~1 advertising interval + a few ms | |
| Connection interval | 7.5 ms to 4 s | a command arrives within about one interval (plus any peripheral latency); 15-50 ms is typical |
| Effect on detection | none | LED code timing comes from a hardware timer or PWM and is unaffected by radio activity on all three |

**The trade-off in one line:** with the LEDs lit the three chips differ by at most ~2 h of
the ~5 h lit time. Waiting armed with Bluetooth on, the nRF54L15 lasts months against about
4-5 days for the ESP32s. The ESP32s keep the ESP-IDF toolchain, and part of firmware v3's
logic.

Why it beats the ESP32 (when standby matters):
- **Radio current:** about 5 mA bursts, against 100 mA or more.
- **Standby:** about 10-15 µA advertising, against about 1 mA.
- **Prototyping:** it carries the charger, buck converter, USB-C and antenna.

## 4. Battery: protected LiPo (Adafruit #2750, 350 mAh)

| Cell | Verdict |
| --- | --- |
| CR2032 / CR2450 | **no**: rated at about 3 mA continuous |
| Varta CP1654 A3 | **no**: Varta *requires* external protection, which no XIAO has; its 60 mA standard charge is also below the XIAO ESP32-C6's 100 mA |
| Adafruit #1317 (150 mAh, protected) | possible with the ESP32-C6 (100 mA charge, below its 150 mA limit), but only ~1.7-2.4 h lit: too tight |
| **Adafruit #2750 (350 mAh, protected, JST-PH)** | **yes**: 36 × 19.6 × 5.2 mm, charge ≤ 350 mA, protects against over-charge, over-discharge (3.0 V) and short circuit |

Run time at the design point (660 nm + bandpass, 20 mA per LED, 50% duty, XIAO ESP32-C6):
- The LEDs average about 50 mA. The ESP32-C6 adds ~3 mA (light sleep between Bluetooth
  events) to ~30 mA (modem sleep), for 53-80 mA in total. That gives **about 3.5-5.3 h lit**
  at 80% usable capacity, which meets the under-2-hour requirement with a 1.75-2.6× margin.
- No-filter fallback at about 60 mA per LED: about 180 mA average, about 1.5 h. Not enough
  for 2 h, so the camera filter is required.

The cell fits on the back of the 50 × 50 mm board next to the XIAO: 19.6 mm plus 21 mm
stacked is 40.6 mm. Keep it away from the antenna end.

## 5. Performance under these constraints (modelled)

| Item | Expected |
| --- | --- |
| Detection at 30 ft | C ≈ 3 at the edge of the view on concrete in full sun (more over grass and overhead); far more at night |
| Localization | the section 1 table; limited by the drone's attitude accuracy above about 0.5 m, a few mm at touchdown |
| Close range | dots very bright at 0.15-0.5 m; shorten the exposure or use the firmware's dim modes |
| Battery | about 3.7-5.3 h lit; ~4-5 days with Bluetooth on standby, ~15 µA in deep sleep; USB-C recharge (100 mA) through the XIAO |
| Board | 50 × 50 mm, LEDs on the front, XIAO and LiPo on the back, about 8 mm thick plus the 15 mm post |

## 6. Schematic notes (you design it; I will check it)

- **LED drive, per LED:**
  - +3V3 → 68 Ω → LED anode; LED cathode → AO3400A drain; source → GND.
  - Gate ← 100 Ω ← XIAO pin; 100 kΩ from gate to GND.
  - Add a 22 µF capacitor at the LED supply.
  - Five LEDs at 20 mA is 100 mA peak from the 600 mA buck, which is fine.
  - Below about 3.4 V battery the 3.3 V rail follows the battery down, so the LEDs dim
    slightly near empty.
- **Battery:** JST-PH 2-pin connector → (optional switch) → the XIAO BAT+ / BAT− pads on its
  underside. Check the connector polarity against Adafruit's wiring.
- **LED positions:** LED centres at the JSON coordinates (mm, board centre is the origin).
  LED E sits on a small riser board 15 mm up. Measure the finished positions, especially
  E's tip.
- **Antenna:** the XIAO's antenna end at the board edge, with no copper on any layer
  beneath it and nothing tall nearby. Put the battery at the opposite side.
- **Also include:** test points on BAT, 3V3, GND and each gate; the XIAO's own buttons stay
  accessible.

## 7. What to send me for validation

The KiCad schematic PDF, the PCB file (or Gerbers plus the position file), and your actual
part choices. I will check:
- LED coordinates against the JSON;
- LED current over the battery voltage range;
- pin mapping (port-1 PWM pins);
- the antenna keep-out;
- battery, charger and protection;
- the riser board for LED E.

## Things to check yourself before ordering

1. The OV9281 listing says **no IR-cut filter**, or you can swap the lens and filter.
2. The XIAO ESP32-C6's pin mapping (D0-D4 = GPIO0, 1, 2, 21, 22) and battery pads match the Seeed schematic and KiCad footprint you use.
3. Whether JLC can assemble the GH CSSPM1.24 (it is in their parts library, or you consign
   it). Otherwise budget a hot plate.
4. The JST-PH polarity of the Adafruit #2750 against your connector footprint.
5. The 660 nm filter disc size fits your lens's rear aperture.
6. The OSLON SSL 120 datasheet's minimum specified current and its Vf at 20 mA (assumed
   1.9 V). Below its binning current it is safe, but its output is not guaranteed.
7. The drone's attitude accuracy (per axis). It sets the localization limit above 0.5 m.

## Must be measured on hardware (cannot be settled on paper)

- The OV9281's response to a 660 nm LED through the filter: a clip at a measured distance
  and current.
- The real lens blur spot.
- The cluster's brightest-pixel signal at 9 m against one LED.
- The beacon's real current with a PPK2.
- The minimum exposure, so the dots don't saturate at 0.15 m.
- The built board's LED and post-tip positions.
