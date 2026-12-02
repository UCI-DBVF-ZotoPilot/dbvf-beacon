# device: the beacon on the payload

Firmware and hardware for the blinking beacon that [../detector](../detector/) looks for. Part of
[dbvf-beacon](../README.md).

## Firmware ([firmware/esp32_beacon](firmware/esp32_beacon/))

v3, ESP32 with ESP-IDF v6.1. Five LEDs (plus an inner group) blink a shared code: square wave,
m-sequence, Manchester or Gold. The RMT hardware times the blinks, so radio and CPU load can't
disturb them. You control it over BLE (device "DBVF-Beacon"; write text commands such as
`mode mseq63; bright 2`) or with the BOOT button. The full command list is at the top of
`main/beacon_main.c`.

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

**Status:** firmware v3 builds, and its codes match `detector/pipeline/codes.py` bit for bit.
Flashing and timing on a scope are not recorded. The PCB is designed and simulated, not built.
**Next:** build one board; port v3 to the ESP32-C6.
