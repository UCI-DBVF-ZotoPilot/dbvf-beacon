"""Phase 5: IR vs visible beacon for the OV9281 drone camera, as an explicit decision matrix.

Part 1 (modelled, from link_budget.py's spectra): contrast C for each beacon option over
grass / concrete / asphalt / soil, the electrical power needed to reach a target
contrast at a lateral offset, and the eye-safety margin.
Part 2 (judgement, documented): scores 1-5 on criteria that the link budget does not
cover, weights, and the weighted total as a function of the terrain mix (vegetation
fraction), so the recommendation's conditions are visible.

Numbers are modelled unless marked; spectra are +/-2x (see link_budget.py).
usage: ir_decision.py [--height-m 9.14] [--target-c 0.3]
"""
import argparse

import numpy as np

ap = argparse.ArgumentParser()
ap.add_argument("--height-m", type=float, default=9.144)
ap.add_argument("--target-c", type=float, default=0.3,
                help="pre-codec contrast needed (Phase 2: ~12 DN post-codec on ~90 DN grass at Pd 0.6, "
                     "MJPEG keeps ~60%% -> ~0.2; 0.3 adds margin)")
args = ap.parse_args()

lam = np.arange(400, 1001, 5.0)
interp = lambda pts: np.interp(lam, [p[0] for p in pts], [p[1] for p in pts])  # noqa: E731
# same coarse spectra as link_budget.py
E_sun = interp([(400, 1.10), (450, 1.45), (500, 1.50), (550, 1.50), (600, 1.48), (650, 1.42), (700, 1.30),
                (750, 1.18), (800, 1.08), (850, 0.98), (890, 0.85), (900, 0.70), (920, 0.45), (940, 0.35),
                (960, 0.50), (980, 0.65), (1000, 0.68)])
grounds = {
    "grass": interp([(400, 0.04), (500, 0.05), (550, 0.11), (600, 0.07), (660, 0.04), (690, 0.05), (720, 0.25),
                     (750, 0.45), (800, 0.48), (900, 0.48), (1000, 0.46)]),
    "concrete": interp([(400, 0.20), (600, 0.28), (800, 0.32), (1000, 0.34)]),
    "asphalt": interp([(400, 0.06), (700, 0.08), (1000, 0.10)]),
    "soil": interp([(400, 0.08), (600, 0.15), (800, 0.22), (1000, 0.27)]),
}
QE = interp([(400, 0.35), (500, 0.55), (600, 0.58), (700, 0.52), (800, 0.42), (850, 0.36), (900, 0.27),
             (940, 0.18), (1000, 0.08)])
d = 5.0
fp = 2 * args.height_m * np.tan(np.radians(35)) / 1280
ETA = 0.4


def bp(c, fwhm=50.0, peak=0.9):
    return np.where(np.abs(lam - c) <= fwhm / 2, peak, 0.0)


# LED options. WPE = optical W out per electrical W in (typical datasheet class values,
# high-power 1 W-class emitters at nominal current; +/-30%). Beam: half-angle (deg) of
# the emitter + optic; "lamb" = bare Lambertian.
OPTIONS = {
    "A: 660 nm + 660/50 BP": dict(nm=660, T=bp(660), wpe=0.45),
    "B: 850 nm + 850/50 BP": dict(nm=850, T=bp(850), wpe=0.40),
    "C: 940 nm + 940/50 BP": dict(nm=940, T=bp(940), wpe=0.40),
    "D: 630 nm red, no filter": dict(nm=630, T=np.ones_like(lam), wpe=0.35),
    "E: 850 nm, no filter": dict(nm=850, T=np.ones_like(lam), wpe=0.40),
    "F: 940 nm, no filter": dict(nm=940, T=np.ones_like(lam), wpe=0.40),
}


def contrast_per_wsr(o, rho):
    B = (rho * E_sun * QE * o["T"]).sum() * d
    return np.pi * ETA * np.interp(o["nm"], lam, QE) * np.interp(o["nm"], lam, o["T"]) / (fp ** 2 * B)


def on_axis_gain(half_deg):
    """radiant intensity (W/sr) per optical W for a uniform cone of the given half angle;
    Lambertian (half 60 deg nominal) -> 1/pi."""
    if half_deg is None:
        return 1 / np.pi
    return 1 / (2 * np.pi * (1 - np.cos(np.radians(half_deg))))


print(f"pixel footprint {fp*100:.2f} cm at {args.height_m:.2f} m; target pre-codec contrast C = {args.target_c}")
print("\n1) contrast per unit radiant intensity (C per W/sr; multiply by the LED's W/sr):")
print(f"   {'option':28s}" + "".join(f"{g:>10s}" for g in grounds))
cpw = {}
for name, o in OPTIONS.items():
    cpw[name] = {g: contrast_per_wsr(o, r) for g, r in grounds.items()}
    print(f"   {name:28s}" + "".join(f"{cpw[name][g]:10.0f}" for g in grounds))

print("\n1b) contrast for a 1 W (electrical) emitter behind a 45-degree half-angle optic, nadir,\n"
      "    9.1 m (C > ~1.5 saturates the LED core if the ground is exposed to mid-gray):")
for name, o in OPTIONS.items():
    I1 = 1.0 * o["wpe"] * on_axis_gain(45)
    print(f"   {name:28s} I = {I1*1e3:4.0f} mW/sr  " + "".join(f"{cpw[name][g]*I1:10.1f}" for g in grounds))

print("\n2) electrical power (mW) to reach the target C at lateral offset x (drone at 9.1 m),\n"
      "   for a 45-degree half-angle optic (cos^4-like falloff ignored inside the cone; slant\n"
      "   range adds 1/r^2; outside the cone the beacon is not seen):")
for x in (0.0, 5.0, 9.0):
    r2 = (args.height_m ** 2 + x ** 2) / args.height_m ** 2
    print(f"   offset {x:4.1f} m (off-axis {np.degrees(np.arctan(x/args.height_m)):4.1f} deg):")
    for name, o in OPTIONS.items():
        g = on_axis_gain(45)
        row = ""
        for gr in grounds:
            I_need = args.target_c / cpw[name][gr] * r2          # W/sr
            P_el = I_need / g / o["wpe"] * 1e3
            row += f"{P_el:10.2f}"
        print(f"     {name:28s}{row}")

# IEC 62471 (exempt group) checks for the IR options at a 200 mm viewing distance,
# simplified: cornea/lens IR irradiance limit E_IR <= 100 W/m^2 (t > 1000 s).
print("\n3) eye safety, IR cornea/lens limit 100 W/m^2 (IEC 62471 exempt, t > 1000 s),\n"
      "   irradiance at distance r from an emitter of radiant intensity I: E = I / r^2")
for I in (0.005, 0.05, 0.3, 1.0):
    print(f"   I = {I*1e3:6.0f} mW/sr: E(200 mm) = {I/0.04:7.2f} W/m^2, E(50 mm) = {I/0.0025:7.1f} W/m^2, "
          f"distance where E = 100 W/m^2: {np.sqrt(I/100)*1e3:5.0f} mm")
I_need_min = min(args.target_c / cpw[n]["grass"] for n in OPTIONS)
I_need_max = max(args.target_c / cpw[n][g] for n in OPTIONS for g in grounds)
print(f"   needed on-axis I for C = {args.target_c} at 9 m, nadir: {I_need_min*1e3:.2f} - {I_need_max*1e3:.1f} mW/sr "
      "across options and grounds")

# ---------------------------------------------------------------- Part 2: decision matrix
CRIT = [  # key, weight, description
    ("veg", 0.0, "contrast over vegetation (computed, terrain-weighted below)"),
    ("man", 0.0, "contrast over man-made / bare ground (computed, terrain-weighted below)"),
    ("duty", 0.15, "camera keeps other duties (nav, mapping, people) without a second camera"),
    ("clutter", 0.12, "background clutter / foliage motion in the band (Phase 1: foliage dominates)"),
    ("glint", 0.08, "sun glints / specular flicker false positives"),
    ("optics", 0.08, "sensor QE, M12 focus shift, filter availability and mounting"),
    ("eye", 0.08, "eye safety (IEC 62471; no blink reflex for IR)"),
    ("covert", 0.05, "visibility to people (depends on the use; scored for 'not distracting')"),
    ("power", 0.07, "LED power / cost / availability"),
    ("codec", 0.04, "MJPEG robustness (same for all on a mono sensor)"),
    ("weather", 0.03, "haze, rain over a 9 m path"),
]
W_CONTRAST = 0.30   # split between veg and man by the terrain mix
JUDGE = {  # 1 (bad) .. 5 (good); reasons in FINDINGS.md
    "A: 660 nm + 660/50 BP": dict(duty=2, clutter=4, glint=2, optics=3, eye=5, covert=2, power=4, codec=3, weather=3),
    "B: 850 nm + 850/50 BP": dict(duty=2, clutter=2, glint=3, optics=4, eye=3, covert=4, power=5, codec=3, weather=3),
    "C: 940 nm + 940/50 BP": dict(duty=2, clutter=3, glint=4, optics=3, eye=3, covert=5, power=4, codec=3, weather=3),
    "D: 630 nm red, no filter": dict(duty=5, clutter=2, glint=2, optics=4, eye=5, covert=2, power=4, codec=3, weather=3),
    "E: 850 nm, no filter": dict(duty=5, clutter=1, glint=2, optics=4, eye=3, covert=4, power=5, codec=3, weather=3),
    "F: 940 nm, no filter": dict(duty=5, clutter=1, glint=2, optics=4, eye=3, covert=5, power=4, codec=3, weather=3),
}


def contrast_score(c):
    """map pre-codec contrast at 5 mW/sr (indicator) to 1..5 on a log scale:
    C 0.1 -> 1, 0.3 -> 2, 1 -> 3, 3 -> 4, >= 10 -> 5."""
    return float(np.clip(1 + 2 * np.log10(max(c, 1e-3) / 0.1), 1, 5))


print("\n4) decision matrix (weighted 1-5 scores; contrast scored for a 5 mW/sr indicator LED):")
rows = {}
for name in OPTIONS:
    c_veg = cpw[name]["grass"] * 0.005
    c_man = np.exp(np.mean([np.log(cpw[name][g] * 0.005) for g in ("concrete", "asphalt", "soil")]))
    rows[name] = dict(veg=contrast_score(c_veg), man=contrast_score(c_man), c_veg=c_veg, c_man=c_man, **JUDGE[name])
hdr = f"   {'option':28s}{'C veg':>7s}{'C man':>7s}" + "".join(f"{k:>8s}" for k, _, _ in CRIT)
print(hdr)
for name, r in rows.items():
    print(f"   {name:28s}{r['c_veg']:7.2f}{r['c_man']:7.2f}" + "".join(f"{r[k]:8.1f}" for k, _, _ in CRIT))
print("   weights: contrast 0.30 (split veg/man by terrain), " +
      ", ".join(f"{k} {w}" for k, w, _ in CRIT if w))
print("\n   weighted total vs vegetation fraction of the terrain:")
fracs = [0.0, 0.25, 0.5, 0.75, 1.0]
print(f"   {'option':28s}" + "".join(f"{f:>8.2f}" for f in fracs))
for name, r in rows.items():
    tot = []
    for fv in fracs:
        s = W_CONTRAST * (fv * r["veg"] + (1 - fv) * r["man"])
        s += sum(w * r[k] for k, w, _ in CRIT if w)
        tot.append(s)
    print(f"   {name:28s}" + "".join(f"{t:8.2f}" for t in tot))
print("\n   same, but if the camera is DEDICATED to the beacon (duty weight -> 0, renormalized):")
for name, r in rows.items():
    tot = []
    for fv in fracs:
        s = W_CONTRAST * (fv * r["veg"] + (1 - fv) * r["man"])
        s += sum(w * r[k] for k, w, _ in CRIT if w and k != "duty")
        tot.append(s / (1 - 0.15))
    print(f"   {name:28s}" + "".join(f"{t:8.2f}" for t in tot))

print("\n5) same matrix with a 1 W emitter (45-degree optic) instead of a 5 mW/sr indicator:")
for name in OPTIONS:
    I1 = OPTIONS[name]["wpe"] * on_axis_gain(45)
    rows[name]["veg"] = contrast_score(cpw[name]["grass"] * I1)
    rows[name]["man"] = contrast_score(np.exp(np.mean([np.log(cpw[name][g] * I1) for g in ("concrete", "asphalt", "soil")])))
for label, drop_duty in (("camera shared with other duties", False), ("dedicated beacon camera", True)):
    print(f"   {label}:")
    for name, r in rows.items():
        tot = []
        for fv in fracs:
            sc = W_CONTRAST * (fv * r["veg"] + (1 - fv) * r["man"])
            sc += sum(w * r[k] for k, w, _ in CRIT if w and not (drop_duty and k == "duty"))
            tot.append(sc / (1 - 0.15) if drop_duty else sc)
        print(f"   {name:28s}" + "".join(f"{t:8.2f}" for t in tot))
