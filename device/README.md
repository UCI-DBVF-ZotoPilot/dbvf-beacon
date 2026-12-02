# device: the beacon on the payload

Firmware and hardware for the blinking beacon that [../detector](../detector/) looks for. Part of
[dbvf-beacon](../README.md).

## Firmware ([firmware/esp32_beacon](firmware/esp32_beacon/))

v3 (simple), ESP32 with ESP-IDF v6.1. Five LEDs blink a shared code. The RMT hardware times the
blinks, so CPU load can't disturb them. The mode names match the detector's `--mode`:

| Mode | Blink |
|---|---|
| `sq1`, `sq12` | 1 Hz or 12.3 Hz square wave |
| `mseq63` (default) | 63-chip m-sequence at 25 chips/s |
| `manch31`, `gold`, `goldper` | Manchester code; Gold code (payload ID); each LED its own Gold code |

The BOOT button steps through the modes; a long press (≥ 1 s) steps the brightness. Code rate, Gold
index and which LEDs are on are constants at the top of `main/beacon_main.c`. Bluetooth control was
removed on 2026-12-01, which shrank the image from 464 KB to 165 KB; it's in git history if needed.

```powershell
cd device\firmware\esp32_beacon
idf.py build            # then, by hand: idf.py -p COMx flash
```

`legacy/` keeps v1 (the 1 Hz blink used for the first clip) and v2 (PWM dimming). They are not built.

## Hardware ([hardware/](hardware/))

| File | What |
|---|---|
| `BEACON_PCB_v0.3.md` | 50 x 50 mm board: 660 nm LEDs, XIAO ESP32-C6, battery; the design decisions |
| `BOM_v0.3.md` | parts list |
| `BEACON_TEMPLATE.md` | LED geometry and how it evolved (v0.1 to v0.2.1) |
| `beacon_layout_v0.2.json` | LED coordinates: **the canonical copy**, read by the detector's experiments |

**Status:** firmware v3 builds, and its codes match `detector/beacon/codes.py` bit for bit (tested).
Flashing and timing on a scope are not recorded. The PCB is designed and simulated, not built.
**Next:** build one board; port v3 to the ESP32-C6.
