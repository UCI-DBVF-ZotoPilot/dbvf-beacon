# Beacon v0.3: bill of materials (2026-11-19)

Prices were checked by research agents on 2026-11-19 and will drift. **Nothing has been
bought.** Lines marked (verify) were not fully confirmed. Order quantities include spares
for a first build by a beginner. Design rationale: `device/hardware/BEACON_PCB_v0.3.md`.

## A. Beacon board (one board, with spares)

| # | Part | Exact part number | Where (vendor part no.) | Unit price | Qty | Notes |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | Radio/MCU module | Seeed Studio **XIAO ESP32-C6**, Seeed 113991254 | DigiKey 1597-113991254-ND (stock varies by region; fallback: Seeed store or The Pi Hut) | ~$5.38 | 2 | One goes on the board, one is for bench firmware work. 100 mA charger; battery protection not checked (the cell is protected). Decided 2026-11-19 instead of the nRF54L15. |
| 2 | LED, 660 nm hyper red, 120 deg | ams OSRAM **GH CSSPM1.24-4T2U-1-1-350-R33** (OSLON SSL 120) | DigiKey 475-GHCSSPM1.24-4T2U-1-1-350-R33CT-ND | ~€1.40 (€0.99 at 10) | 10 | Active. 3.0 x 3.0 mm, pads underneath: needs a hot plate, hot air or JLC assembly. Not an iron. |
| 2-alt | LED alternative | Cree LED **XPEBPR-L1-0000-00C01** (XP-E2 Photo Red) | DigiKey XPEBPR-L1-0000-00C01CT-ND | ~£1.52 | (10) | 3.45 x 3.45 mm, 130 deg. Different footprint: choose one LED before layout. |
| 3 | N-MOSFET, logic level, SOT-23 | AOS **AO3400A** | DigiKey 785-1000-1-ND | ~£0.24 | 10 | Vgs(th) at most 1.45 V; fully on at 2.5 V. Iron-solderable. |
| 4 | LED series resistor, 0805 1% | Yageo **RC0805FR-0768RL** (68 Ω) | DigiKey 311-68.0CRCT-ND / Mouser 603-RC0805FR-0768RL | ~$0.10 | 10 | About 20 mA per LED from 3.3 V (Vf ≈ 1.9 V, assumed). This is the design point with the camera bandpass filter. |
| 5 | LED resistor for higher current (fallback) | Yageo **RC0805FR-0722RL** (22 Ω) (verify DigiKey number) | DigiKey 311-22.0CRCT-ND (pattern, verify) | ~$0.10 | 10 | About 60 mA per LED, for a camera **without** a bandpass filter. 0805 is fine at 50% duty (~40 mW). |
| 6 | Gate series resistor | Yageo RC0805FR-07100RL (100 Ω) | DigiKey 311-100CRCT-ND (verify) | ~$0.10 | 10 | |
| 7 | Gate pull-down | Yageo RC0805FR-07100KL (100 kΩ) | DigiKey 311-100KCRCT-ND (verify) | ~$0.10 | 10 | Keeps the LEDs off while the MCU boots. |
| 8 | Bulk capacitor at the LED supply | 22 µF 10 V X5R 0805, e.g. Samsung CL21A226MQQNNNE (verify) | DigiKey / LCSC | ~$0.10 | 5 | Absorbs the LED switching peaks. Fit 1-2 near the LEDs. |
| 9 | Battery, protected LiPo | **Adafruit #2750**, 3.7 V 350 mAh, protection circuit, JST-PH 2-pin | Adafruit 2750 | $6.95 | 2 | 36 x 19.6 x 5.2 mm. Charge limit 350 mA, so the XIAO's 200 mA is fine. Protection covers over-charge, over-discharge (3.0 V) and short circuit. |
| 10 | Battery connector on the board | JST PH 2-pin, right angle, SMD: **S2B-PH-SM4-TB** (verify) | DigiKey 455-1749-1-ND (verify) | ~$0.60 | 3 | Mates with the Adafruit cell. **Check polarity:** Adafruit's red/black order must match your footprint. |
| 11 | Power switch (optional) | Slide switch SPDT, e.g. C&K JS102011SAQN (verify) | DigiKey | ~$0.50 | 2 | In series with the battery positive. |
| 12 | Raised-LED post | 2.54 mm male pin header, extra long (≥ 15 mm above the board), or two 15 mm M2 brass standoffs plus a 6 x 6 mm riser PCB | any | ~$1 | 1 strip | LED E sits on a tiny riser board (panelize it in the same PCB order). Measure the finished tip position (the "calibrated board"). |
| 13 | PCB | 2-layer FR4, 50 x 50 mm, 1.6 mm, HASL | JLCPCB (5 pcs) | ~$2 + shipping | 5 | Optional JLC assembly of items 2-8: about $8 setup plus about $3 per "extended" part. Check that the LED is in JLC's library, or consign it. |

Approximate cost for one beacon plus spares: **about $75-90** with parts and PCB, before
shipping, tools and camera parts.

## B. Camera side (decides how bright the LEDs must be)

| # | Part | Detail | Price | Notes |
| --- | --- | --- | --- | --- |
| 14 | OV9281 module | Buy a version **without an IR-cut filter** (or one where the lens and filter can be swapped). Many Arducam OV9281 modules ship with a 650 nm IR-cut, which removes about 70% of a 660 nm LED. | varies | Manual check before ordering: the listing must say "no IR filter" or "IR-cut: none". |
| 15 | 660 nm bandpass disc | Commonlands **660 nm bandpass, 30 nm FWHM** (loose disc or square, glued behind an M12 lens): commonlands.com/products/660nm-bandpass-filter-30nm-fwhm | ~$12 | Cuts the LED current needed about 12×. The camera still gives a usable mono image in daylight (raise the exposure). Pick the disc size that fits the lens's rear aperture. |
| 16 | Spare M12 lens (no IR-cut) | same focal length and FOV as the drone lens (about 70 deg HFOV) | $10-20 | Glue the filter to the spare and keep the original clean. Refocus after fitting. |

## C. Tools for a beginner

| Tool | Suggestion | Approx. price | Needed? |
| --- | --- | --- | --- |
| Soldering iron | Pine64 **Pinecil V2** (USB-C PD) | $26-36 | yes |
| Solder | 0.5 mm 63/37 rosin-core (e.g. Kester 44) or lead-free SAC305 | ~$15-25 | yes |
| Flux | no-clean flux pen or gel (e.g. MG Chemicals 8341). Beware fake Amtech. | ~$12 | yes |
| Tweezers | ESD fine tip (e.g. Hakko CHP 7-SA) | ~$8 | yes |
| Multimeter | UNI-T UT61E+ or AstroAI | $25-60 | yes |
| Hot plate (for the LEDs' underside pads) | Miniware MHP30 or similar | ~$80 | only if JLC does not assemble the LEDs |
| Solder paste | low-temperature or SAC305 paste syringe | ~$10 | with the hot plate |
| Current measurement | Nordic **PPK2** (µA to A, logs the beacon's draw) | ~$89 | strongly recommended for learning; replaces the guessed currents with real ones |
| Safety | LiPo-safe bag, safety glasses, fume extraction or fan | ~$20 | yes |

## D. Software (free)

KiCad 9; ESP-IDF v6.1 (already installed), target `esp32c6`; Nordic nRF Connect mobile app
(a generic BLE client for beacon commands).

## E. Where to buy: direct links (checked 2026-11-19)

DigiKey stocks everything except the filter and the iron. The XIAO ESP32-C6 is listed, but
stock varies by region. Adafruit #2750 is not on DigiKey. Use DigiKey's **1528-4237-ND**
instead: Adafruit #4237, the same 3.7 V 350 mAh protected cell with a 25 mm cable (verify
the dimensions on the listing).

| Item | Buy here | DigiKey part no. |
| --- | --- | --- |
| LED (OSLON SSL 120 hyper red) | https://www.digikey.com/en/products/detail/ams-osram-usa-inc/GH-CSSPM1-24-4T2U-1-1-350-R33/19105597 | 475-GHCSSPM1.24-4T2U-1-1-350-R33CT-ND |
| LED alternative (Cree XP-E2 Photo Red) | https://www.digikey.com/en/products/detail/cree-led/XPEBPR-L1-0000-00C01/9998281 | XPEBPR-L1-0000-00C01CT-ND |
| MOSFET AO3400A (Alpha & Omega, not the UMW clone) | https://www.digikey.com/en/products/detail/alpha-omega-semiconductor-inc/AO3400A/1855772 | 785-1000-1-ND |
| 68 Ω 0805 | https://www.digikey.com/en/products/detail/yageo/RC0805FR-0768RL/731044 | 311-68.0CRCT-ND |
| 22 Ω 0805 | https://www.digikey.com/en/products/result?keywords=RC0805FR-0722RL | (search) |
| 100 Ω 0805 | https://www.digikey.com/en/products/result?keywords=RC0805FR-07100RL | (search) |
| 100 kΩ 0805 | https://www.digikey.com/en/products/result?keywords=RC0805FR-07100KL | (search) |
| 22 µF 10 V 0805 | https://www.digikey.com/en/products/result?keywords=CL21A226MQQNNNE | (search) |
| JST-PH 2-pin SMD right-angle header | https://www.digikey.com/en/products/detail/jst-sales-america-inc/S2B-PH-SM4-TB/926655 | 455-S2B-PH-SM4-TBCT-ND |
| Battery, protected 350 mAh LiPo (Adafruit #4237) | https://www.digikey.com/en/products/result?keywords=1528-4237-ND | 1528-4237-ND |
| Slide switch (optional) | https://www.digikey.com/en/products/result?keywords=JS102011SAQN | (search) |
| Nordic PPK2 (current meter) | https://www.digikey.com/en/products/result?keywords=NRF-PPK2 | (search) |
| Seeed XIAO ESP32-C6 | https://www.digikey.com/en/products/detail/seeed-technology-co-ltd/113991254/24613066 | 1597-113991254-ND |
| 660 nm bandpass 30 nm disc | https://commonlands.com/products/660nm-bandpass-filter-30nm-fwhm | Commonlands only |
| Pinecil V2 iron | https://pine64.com (official store) | not at DigiKey |

Camera: the user's Arducam (Amazon B096M5DKY6) is listed as "No IR-CUT filter, sensitive to
IR". That is the right type: 660 nm passes. Check that the filter disc fits behind its lens.
