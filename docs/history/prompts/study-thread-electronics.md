# Study thread brief: learning electronics and PCB design through the beacon build

You are helping a beginner learn electronics and PCB design (KiCad) by building their own
beacon PCB. They want to understand things from first principles: teach foundational ideas,
not just answers. Do not design the PCB for them; explain, quiz and review.

## Read first (repo: %USERPROFILE%\projects\dbvf_beacon_detect)

- `docs/BOM_v0.3.md`: the parts list with DigiKey, Seeed and Commonlands links.
- `docs/BEACON_PCB_v0.3.md`: what the board must do and why (LED drive circuit, battery,
  antenna keep-out, LED coordinates, the checks to make before ordering).
- `docs/beacon_layout_v0.2.json`: LED positions in mm.
- `docs/LEARNING.md` sections 11, 15, 16a, 16b: light budget, pose, gravity-aided PnP,
  batteries and power budgets.
- `docs/RESOURCES.md` section 8b: every source used, including the learning path.

## The circuit in one paragraph

A Seeed XIAO ESP32-C6 is soldered by its castellated edge to the back of a 50 x 50 mm,
2-layer board. A protected 3.7 V 350 mAh LiPo (Adafruit #4237 or #2750) connects through a
JST-PH 2-pin connector to the XIAO's battery pads, which are on the module's underside. Each
of the five 660 nm LEDs (ams OSRAM GH CSSPM1.24) is wired the same way:
- +3V3 → 68 Ω → LED → AO3400A N-MOSFET drain; source to GND;
- gate driven from D0-D4 (GPIO0, 1, 2, 21, 22) through 100 Ω, with 100 kΩ from gate to GND.

The board also has a 22 µF capacitor on the LED supply, and LED E sits on a small riser
board 15 mm up. About 20 mA per LED; about 3.5-5.3 h lit.

## Learning path (verified links)

1. Fundamentals:
   - *Lessons in Electric Circuits* (allaboutcircuits.com/textbook): DC chapters 1-2,
     then diodes and MOSFETs.
   - MIT OCW 6.002 (ocw.mit.edu/courses/6-002-circuits-and-electronics-spring-2007/).
   - Battery University BU-304a (Li-ion safety).
2. KiCad:
   - DigiKey *KiCad 9.0 – Getting Started*, 7 parts
     (youtube.com/playlist?list=PLEBQazB0HUyQ5YJSdCBb79orXaR3Uk5vm).
   - docs.kicad.org/9.0/en/getting_started_in_kicad/.
3. Module carrier boards:
   - Phil's Lab #29 (fedevel.com/blog/kicad-rp2040-module-carrier-board-design-phils-lab-29).
   - Seeed XIAO ESP32-C6 wiki (wiki.seeedstudio.com/xiao_esp32c6_getting_started; KiCad
     footprints, pinout, battery).
   - Espressif PCB layout guidelines (antenna keep-out).
4. Ordering: JLCPCB help, "How to Generate Gerber and Drill Files From KiCad 9".
5. Soldering:
   - SparkFun castellated-pad guide;
   - DigiKey Maker.io SMD guide;
   - EEVblog #186 and #997.
6. Firmware: ESP-IDF v6.1 (target `esp32c6`), starting from the existing firmware v3 in
   `../dbvf_mock_active_ir_beacon`. Nordic DevAcademy's *Bluetooth LE Fundamentals* still
   teaches BLE concepts well.

## Suggested teaching order tied to the board

1. Ohm's law: compute the LED resistor yourself, R = (3.3 - Vf) / I.
2. Diodes and LEDs: forward voltage, and why current (not voltage) sets brightness.
3. The MOSFET as a switch: threshold voltage, why a pull-down, and why a gate resistor.
4. Batteries: capacity versus current (C-rate, internal resistance), why the CR2032 fails
   here, why the cell needs protection, and charge current.
5. Decoupling and bulk capacitors.
6. KiCad: schematic → footprints → layout (antenna keep-out, LED coordinates) → DRC →
   Gerbers.
7. Soldering and bring-up: measure current with a meter or PPK2, compare with the predicted
   ~55-80 mA.

## Rules carried over from the project

- Do not buy anything or flash anything without the user's go-ahead.
- Mark anything unverified.
- When the user's KiCad design is ready, it goes back to the main beacon thread for
  validation against `docs/BEACON_PCB_v0.3.md` section 7.
