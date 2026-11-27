"""Daylight LED-vs-ground contrast for a nadir-looking camera (rough link budget).

Contrast C = (LED signal in its brightest pixel) / (sunlit ground signal in one pixel).
Aperture and exposure cancel, which leaves:

    C = pi * eta * I * QE(led) * T(led) / ( footprint^2 * B )
    B = integral over lambda of rho(lambda) * E_sun(lambda) * QE(lambda) * T(lambda)

  I          LED radiant intensity toward the camera (W/sr; on-axis for a nadir view)
  eta        fraction of the LED's image landing in its brightest pixel (PSF; about 0.4)
  footprint  ground size of one pixel (m) = 2 h tan(HFOV/2) / width_px
  E_sun      clear-sky global irradiance on the ground (W/m^2/nm), noon, mid-latitude
  rho        ground reflectance (Lambertian)

All spectra are coarse, piecewise-linear, textbook-shape curves. The ratios
between configurations are the useful output (about +/-2x); the absolute
numbers are order-of-magnitude. OV9281 QE: the visible values are assumed;
QE(940)/QE(850) = 0.5 follows the datasheet sensitivities (13000 vs 6500).

usage: link_budget.py [--height-m 9.14] [--hfov 70] [--width 1280]
"""
import argparse

import numpy as np

ap = argparse.ArgumentParser()
ap.add_argument("--height-m", type=float, default=9.144)  # 30 ft
ap.add_argument("--hfov", type=float, default=70.0)
ap.add_argument("--width", type=int, default=1280)
ap.add_argument("--eta", type=float, default=0.4)
args = ap.parse_args()

lam = np.arange(400, 1001, 5.0)
interp = lambda pts: np.interp(lam, [p[0] for p in pts], [p[1] for p in pts])
E_sun = interp([(400, 1.10), (450, 1.45), (500, 1.50), (550, 1.50), (600, 1.48), (650, 1.42), (700, 1.30),
                (750, 1.18), (800, 1.08), (850, 0.98), (890, 0.85), (900, 0.70), (920, 0.45), (940, 0.35),
                (960, 0.50), (980, 0.65), (1000, 0.68)])  # water-vapour dip around 940 nm
grass = interp([(400, 0.04), (500, 0.05), (550, 0.11), (600, 0.07), (660, 0.04), (690, 0.05), (720, 0.25),
                (750, 0.45), (800, 0.48), (900, 0.48), (1000, 0.46)])  # chlorophyll red dip, NIR plateau
concrete = interp([(400, 0.20), (600, 0.28), (800, 0.32), (1000, 0.34)])
asphalt = interp([(400, 0.06), (700, 0.08), (1000, 0.10)])
soil = interp([(400, 0.08), (600, 0.15), (800, 0.22), (1000, 0.27)])
QE = interp([(400, 0.35), (500, 0.55), (600, 0.58), (700, 0.52), (800, 0.42), (850, 0.36), (900, 0.27),
             (940, 0.18), (1000, 0.08)])  # mono OV9281, no IR-cut


def bandpass(center, fwhm=50.0, peak=0.9):
    return np.where(np.abs(lam - center) <= fwhm / 2, peak, 0.0)


nofilter = np.ones_like(lam)
fp = 2 * args.height_m * np.tan(np.radians(args.hfov / 2)) / args.width
print(f"pixel footprint at {args.height_m:.2f} m: {fp*100:.2f} cm")

configs = [  # name, LED nm, filter
    ("red 630, no filter", 630, nofilter),
    ("red 660, 660/50 bandpass", 660, bandpass(660)),
    ("IR 850, no filter", 850, nofilter),
    ("IR 850, 850/50 bandpass", 850, bandpass(850)),
    ("IR 940, 940/50 bandpass", 940, bandpass(940)),
]
grounds = [("grass", grass), ("concrete", concrete), ("asphalt", asphalt), ("bare soil", soil)]
leds = [("5 mm indicator, 5 mW/sr", 0.005), ("1 W emitter, 200 mW/sr", 0.2)]

d = lam[1] - lam[0]
print("\ncontrast C = LED pixel / ground pixel (C >~ 0.05 is comfortably detectable with lock-in;"
      " C > ~1 starts to saturate)")
hdr = "".join(f"{g:>12s}" for g, _ in grounds)
for lname, I in leds:
    print(f"\n{lname}:")
    print(f"  {'configuration':30s}{hdr}")
    for name, led_nm, T in configs:
        qe_led = np.interp(led_nm, lam, QE) * np.interp(led_nm, lam, T)
        row = ""
        for _, rho in grounds:
            B = (rho * E_sun * QE * T).sum() * d
            C = np.pi * args.eta * I * qe_led / (fp ** 2 * B)
            row += f"{C:12.2f}"
        print(f"  {name:30s}{row}")

print("\nshare of a no-filter mono pixel's grass signal coming from >700 nm (NIR): "
      f"{100*(grass*E_sun*QE)[lam>700].sum()/(grass*E_sun*QE).sum():.0f}%")
