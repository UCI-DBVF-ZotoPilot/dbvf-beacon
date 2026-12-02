"""Power budget for the compact beacon: LED wavelength x camera filter x LED part x MCU x battery.

Chain (all MODELLED; datasheet typicals, +/-30% LEDs, spectra +/-2x as in link_budget.py):
  1. required radiant intensity toward the drone, I_req (W/sr), for a target pre-codec
     contrast C at 9.14 m altitude and a lateral offset (slant range and off-axis angle),
     worst ground of {grass, concrete, asphalt, soil}; same sun/ground/QE spectra as
     experiments/ir_decision.py, plus the Commonlands dual-band visible+940 filter;
  2. LED peak current. The five LEDs are 2-5.5 px apart at 9 m (partly resolved), so they do
     NOT add fully: the brightest pixel of the rendered cluster (pixel-integrated Gaussian
     PSF, random sub-pixel position and yaw) is computed as a multiple G of one LED's flux,
     replacing the fixed ETA = 0.4 single-LED assumption of link_budget.py;
  3. average current while lit (code duty ~50%) + MCU (BLE connected/advertising);
  4. battery: lit time and standby time for candidate cells, with each cell's continuous
     current limit (a cell that cannot deliver the average current is marked "no").
usage: power_budget.py [--target-c 1.0] [--offset-m 9] [--standby-h 24] [--lit-min 30]
"""
import argparse
from pathlib import Path

import numpy as np

ap = argparse.ArgumentParser()
ap.add_argument("--height-m", type=float, default=9.144)
ap.add_argument("--offset-m", type=float, default=6.4,
                help="lateral offset; a nadir 70x47 deg camera at 9.14 m sees at most 6.4 m across the width, 7.5 m at the corners")
ap.add_argument("--psf-sigma", type=float, default=0.8, help="optical blur, Gaussian sigma in pixels (descent_study uses 0.8)")
# the LED layout lives with the beacon hardware design (device/hardware/)
LAYOUT = Path(__file__).resolve().parents[2] / "device" / "hardware" / "beacon_layout_v0.2.json"
ap.add_argument("--layout-file", default=str(LAYOUT))
ap.add_argument("--pool", action="store_true",
                help="detector pools the demodulated signal over the cluster footprint (spatial matched filter) "
                     "instead of using the single brightest pixel; assumes pixel-independent noise")
ap.add_argument("--target-c", type=float, default=1.0, help="design contrast (0.3 = bare detection threshold, Phase 2/5)")
ap.add_argument("--duty", type=float, default=0.5, help="fraction of time the LEDs are ON in the code")
ap.add_argument("--standby-h", type=float, default=24.0, help="hours advertising (LEDs off) before the drone arrives")
ap.add_argument("--lit-min", type=float, default=30.0, help="minutes lit per mission")
a = ap.parse_args()

lam = np.arange(400, 1001, 5.0)
d = 5.0
interp = lambda pts: np.interp(lam, [p[0] for p in pts], [p[1] for p in pts])  # noqa: E731
E_sun = interp([(400, 1.10), (450, 1.45), (500, 1.50), (550, 1.50), (600, 1.48), (650, 1.42), (700, 1.30),
                (750, 1.18), (800, 1.08), (850, 0.98), (890, 0.85), (900, 0.70), (920, 0.45), (940, 0.35),
                (960, 0.50), (980, 0.65), (1000, 0.68)])
GROUNDS = {
    "grass": interp([(400, 0.04), (500, 0.05), (550, 0.11), (600, 0.07), (660, 0.04), (690, 0.05), (720, 0.25),
                     (750, 0.45), (800, 0.48), (900, 0.48), (1000, 0.46)]),
    "concrete": interp([(400, 0.20), (600, 0.28), (800, 0.32), (1000, 0.34)]),
    "asphalt": interp([(400, 0.06), (700, 0.08), (1000, 0.10)]),
    "soil": interp([(400, 0.08), (600, 0.15), (800, 0.22), (1000, 0.27)]),
}
QE = interp([(400, 0.35), (500, 0.55), (600, 0.58), (700, 0.52), (800, 0.42), (850, 0.36), (900, 0.27),
             (940, 0.18), (1000, 0.08)])
ETA = 0.4                                   # link_budget.py's single-LED peak fraction; replaced by G below
fp = 2 * a.height_m * np.tan(np.radians(35)) / 1280
FX = 914.0


def band(c, fwhm, peak=0.9):
    return np.where(np.abs(lam - c) <= fwhm / 2, peak, 0.0)


FILTERS = {
    "none": np.ones_like(lam),
    "660/30 BP (CBP660)": band(660, 30),
    "940 BP ~80 nm (CBP940)": band(940, 80),
    "dual VIS+940 (CDB941)": np.clip(band(525, 250, 0.9) + band(940, 60, 0.9), 0, 0.9),   # ~400-650 + 910-970
    # stock IR-cut on many OV9281 modules (Arducam: 650 nm): ~90% below 630, 50% at 650, ~0 above 670
    "IR-cut 650": np.interp(lam, [400, 630, 650, 670, 1000], [0.9, 0.9, 0.45, 0.02, 0.02]),
}


def contrast_per_wsr(nm, T, rho):
    B = (rho * E_sun * QE * T).sum() * d
    return np.pi * ETA * np.interp(nm, lam, QE) * np.interp(nm, lam, T) / (fp ** 2 * B)


from scipy.special import erf  # noqa: E402

LAY = np.array(__import__("json").load(open(a.layout_file))["leds_mm"], float)[:, :2] / 1000.0


def peak_gain(n_leds, dist_m, sigma, trials=400, seed=0, pooled=False):
    """mean brightest-pixel value (or, pooled, the matched-filter gain sqrt(sum s^2)), in units of
    one LED's total flux, for the cluster (or 1 LED)."""
    r = np.random.default_rng(seed)
    g = []
    for _ in range(trials):
        th = r.uniform(0, 2 * np.pi)
        Rz = np.array([[np.cos(th), -np.sin(th)], [np.sin(th), np.cos(th)]])
        pts = (LAY[:n_leds] - (LAY[:n_leds].mean(0) if n_leds > 1 else LAY[:1])) @ Rz.T * FX / dist_m + r.uniform(0, 1, 2)
        xs = np.arange(int(pts[:, 0].min()) - 4, int(pts[:, 0].max()) + 5)
        ys = np.arange(int(pts[:, 1].min()) - 4, int(pts[:, 1].max()) + 5)
        img = np.zeros((len(ys), len(xs)))
        for u, v in pts:
            fx_ = 0.5 * (erf((xs + 0.5 - u) / (np.sqrt(2) * sigma)) - erf((xs - 0.5 - u) / (np.sqrt(2) * sigma)))
            fy_ = 0.5 * (erf((ys + 0.5 - v) / (np.sqrt(2) * sigma)) - erf((ys - 0.5 - v) / (np.sqrt(2) * sigma)))
            img += np.outer(fy_, fx_)
        g.append(np.sqrt((img ** 2).sum()) if pooled else img.max())
    return float(np.mean(g))


slant = np.hypot(a.height_m, a.offset_m)
off_deg = np.degrees(np.arctan2(a.offset_m, a.height_m))
range_gain = (slant / a.height_m) ** 2      # contrast model is referenced to nadir at height_m
G1 = peak_gain(1, slant, a.psf_sigma)
G5 = peak_gain(5, slant, a.psf_sigma, pooled=a.pool)
eta_scale = ETA / G5                        # converts link_budget's per-LED (ETA=0.4) intensity to "per LED in this cluster"

# LED parts (typical, on-axis): intensity per mA at the rated current, half angle, Vf, package, status
LEDS = {
    630: [("ams OSRAM OSLON SSL 120 red ~625 nm (class; verify part)", (380 / np.pi) / 350, 60, 2.1, "3.0x3.0 mm",
           "assumed ~380 mW at 350 mA (unverified placeholder)")],
    940: [("Vishay VSMY5940X01", 13 / 100, 60, 1.45, "0805", "active (verify)"),
          ("ams OSRAM SFH 4043", 6 / 70, 70, 1.6, "0402", "verify (sibling SFH 4053 is LTB)"),
          ("ams OSRAM SFH 4180S", 280 / 1000, 65, 1.6, "P1616 1.6x1.6", "not for new designs / LTB")],
    660: [("ams OSRAM OSLON SSL 120 hyper red GH CSSPM1.24", (480 / np.pi) / 350, 60, 2.07, "3.0x3.0 mm",
           "active; 400-560 mW (typ ~480) at 350 mA, 120 deg (DigiKey/ams OSRAM)"),
          ("Cree LED XP-E2 Photo Red XPEBPR-L1-0000-00C01", (438 / np.pi) / 350, 65, 2.05, "3.45x3.45 mm",
           "active; ~438 mW at 350 mA, 130 deg (DigiKey)")],
}
OPTIONS = [  # (name, LED nm, filter key)
    ("660 nm, camera without IR-cut", 660, "none"),
    ("660 nm, camera WITH 650 nm IR-cut (stock Arducam)", 660, "IR-cut 650"),
    ("~625 nm red, camera WITH 650 nm IR-cut", 630, "IR-cut 650"),
    ("660 nm + 660/30 bandpass", 660, "660/30 BP (CBP660)"),
    ("940 nm, no filter", 940, "none"),
    ("940 nm + dual VIS+940 filter (camera keeps visible)", 940, "dual VIS+940 (CDB941)"),
    ("940 nm + 940 bandpass (dedicated landing camera)", 940, "940 BP ~80 nm (CBP940)"),
]
MCU = {  # average current (mA): lit = BLE connected/advertising + timers + PWM; standby = advertising 1 s
    "ESP32-WROOM (current v3)": dict(lit=25.0, standby=1.5, note="radio peaks >100 mA; light-sleep BLE ~1-2 mA (forum, measured)"),
    "ESP32-C3-MINI": dict(lit=12.0, standby=1.0, note="light sleep 130 uA datasheet, ~1.1 mA measured (forum)"),
    "nRF52832 (Raytac MDBT42Q)": dict(lit=1.0, standby=0.015, note="TX 0 dBm ~5-6.4 mA burst; ~10 uA avg advertising at 1 s"),
    "nRF54L15 (XIAO / 6x6 module)": dict(lit=0.8, standby=0.010, note="TX 0 dBm 4.8 mA, RX 3.4 mA burst (Nordic)"),
    "XIAO ESP32-C6 (chosen)": dict(lit=15.0, standby=2.5, note="Seeed board table: light sleep ~2.5 mA, modem sleep ~30 mA; lit taken mid-range"),
    "EFR32BG22 (BGM220S 6x6)": dict(lit=0.8, standby=0.010, note="TX 0 dBm 4.6-4.8 mA, EM2 1.4 uA (Silabs)"),
}
BATTERIES = [  # name, capacity mAh, nominal V, max continuous mA, size, note
    ("Adafruit 2750 LiPo (protected)", 350, 3.7, 350, "36 x 19.6 x 5.2 mm", "protected; charge <= 350 mA so the XIAO's 200 mA is OK"),
    ("Adafruit 1317 LiPo (protected)", 150, 3.7, 150, "19.75 x 26 x 3.8 mm", "protected, but max charge 150 mA < XIAO's 200 mA: not OK"),
    ("CR2032", 225, 3.0, 3, "20 x 3.2 mm", "primary; 3 mA cont / ~15-20 mA pulse recommended (EEMB, Duracell)"),
    ("CR2450", 620, 3.0, 4, "24.5 x 5.0 mm", "primary; similar chemistry limits (verify)"),
    ("Varta CoinPower CP1254", 50, 3.7, 100, "12.1 x 5.4 mm", "Li-ion coin, rechargeable (verify rating)"),
    ("Varta CoinPower CP1654 A3", 120, 3.7, 240, "16.1 x 5.4 mm", "needs 60 mA charge + external protection: NOT OK on a XIAO (200 mA, no PCM)"),
    ("LiPo 401020", 160, 3.7, 160, "22 x 11 x 4.1 mm", "seller data; needs protection + charger; 1C assumed"),
    ("LiPo 402030", 200, 3.7, 200, "30 x 20 x 4 mm", "seller data 160-320 mAh; 1C assumed (10C types exist)"),
    ("CR2 (Li-MnO2)", 800, 3.0, 1000, "15.6 x 27 mm", "primary; ~1 A pulses, cold-tolerant (verify)"),
]

print(f"geometry: drone {a.height_m:.1f} m up, {a.offset_m:.1f} m lateral -> slant {slant:.1f} m, {off_deg:.1f} deg off the LED axis")
print(f"design contrast C = {a.target_c} (0.3 = bare detection threshold), worst of 4 grounds, LED duty {a.duty}\n")
print(f"brightest pixel (units of one LED's flux), PSF sigma {a.psf_sigma} px at {slant:.1f} m: single LED {G1:.2f}, "
      f"5-LED cluster {G5:.2f} (old model assumed 0.4 per LED x 5 = 2.0)")
print("1) required intensity toward the drone (mW/sr) and total LED current (sum over the 5 pose LEDs)")
rows = []
for name, nm, fk in OPTIONS:
    T = FILTERS[fk]
    cs = {g: contrast_per_wsr(nm, T, rho) for g, rho in GROUNDS.items()}
    worst_g = min(cs, key=cs.get)
    I_req = a.target_c / cs[worst_g] * range_gain * eta_scale         # W/sr per LED toward the drone
    print(f"   {name:52s} worst ground {worst_g:8s} I_req = {1e3*I_req:8.2f} mW/sr per LED")
    for part, mw_per_ma, half, vf, pkg, status in LEDS[nm]:
        cosf = max(np.cos(np.radians(off_deg)), 0.05) if off_deg < half + 15 else 0.05
        per_led = 1e3 * I_req / (mw_per_ma * cosf)                    # mA per LED
        i_peak_total = 5 * per_led
        rows.append((name, part, i_peak_total, per_led, vf))
        print(f"      {part:42s} {pkg:14s} {mw_per_ma:6.3f} mW/sr/mA  peak total {i_peak_total:8.1f} mA "
              f"({per_led:6.1f} mA per LED x5)  [{status}]")

print(f"\n2) mission: standby {a.standby_h:.0f} h advertising, lit {a.lit_min:.0f} min; average current while lit = "
      f"LED peak x duty + MCU")
best = {}
for name, nm, fk in OPTIONS:
    cand = [r for r in rows if r[0] == name]
    r = min(cand, key=lambda x: x[2])                                 # most efficient listed part
    best[name] = r
for mcu, m in MCU.items():
    print(f"\n   MCU {mcu}  ({m['note']})")
    for name, (_, part, ipk, per_led, vf) in best.items():
        i_lit = ipk * a.duty + m["lit"]
        q_mission = i_lit * a.lit_min / 60 + m["standby"] * a.standby_h   # mAh
        cells = []
        for bn, cap, v, imax, size, note in BATTERIES:
            if i_lit > imax:
                cells.append(f"{bn}: no")
                continue
            usable = cap * (0.8 if "LiPo" in bn or "CoinPower" in bn else 0.7)
            missions = usable / q_mission
            cells.append(f"{bn}: {missions:.1f}x")
        print(f"      {name:52s} lit avg {i_lit:7.1f} mA, mission {q_mission:6.1f} mAh | " + "; ".join(cells))
print("\n   (Nx = missions per charge/cell with 70-80% of rated capacity usable; 'no' = average current above the cell's"
      " continuous rating)")
print("\n3) batteries considered:")
for bn, cap, v, imax, size, note in BATTERIES:
    print(f"   {bn:28s} {cap:5d} mAh {v:.1f} V  cont <= {imax:5d} mA  {size:16s} {note}")
