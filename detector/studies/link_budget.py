"""Daylight link budget: how bright is an LED against sunlit ground, for a nadir camera?

Prints the contrast C = (LED's brightest pixel) / (one sunlit ground pixel) for several LED colours
and camera filters over four grounds, plus the share of a grass pixel's signal that is near-infrared.
Result behind the decision "a filter matters more than the LED's colour" (docs/overview.md).
All MODELLED (beacon/optics.py): ratios good to about +/-2x.

    python studies/link_budget.py [--height-m 9.14] [--hfov 70] [--width 1280] [--eta 0.4]
"""
import argparse

from beacon import optics
from beacon.optics import GROUNDS, LAM, NO_FILTER, bandpass

ap = argparse.ArgumentParser()
ap.add_argument("--height-m", type=float, default=9.144)  # 30 ft
ap.add_argument("--hfov", type=float, default=70.0)
ap.add_argument("--width", type=int, default=1280)
ap.add_argument("--eta", type=float, default=0.4, help="share of the LED's image in its brightest pixel")
args = ap.parse_args()

fp = optics.footprint(args.height_m, args.hfov, args.width)
print(f"pixel footprint at {args.height_m:.2f} m: {fp*100:.2f} cm")

configs = [  # name, LED wavelength (nm), camera filter
    ("red 630, no filter", 630, NO_FILTER),
    ("red 660, 660/50 bandpass", 660, bandpass(660)),
    ("IR 850, no filter", 850, NO_FILTER),
    ("IR 850, 850/50 bandpass", 850, bandpass(850)),
    ("IR 940, 940/50 bandpass", 940, bandpass(940)),
]
grounds = [("grass", "grass"), ("concrete", "concrete"), ("asphalt", "asphalt"), ("bare soil", "soil")]
leds = [("5 mm indicator, 5 mW/sr", 0.005), ("1 W emitter, 200 mW/sr", 0.2)]

print("\ncontrast C = LED pixel / ground pixel (C >~ 0.05 is comfortably detectable with lock-in;"
      " C > ~1 starts to saturate)")
hdr = "".join(f"{label:>12s}" for label, _ in grounds)
for lname, intensity in leds:
    print(f"\n{lname}:")
    print(f"  {'configuration':30s}{hdr}")
    for name, led_nm, filt in configs:
        row = "".join(f"{optics.contrast(intensity, led_nm, filt, GROUNDS[g], fp, args.eta):12.2f}" for _, g in grounds)
        print(f"  {name:30s}{row}")

grass_signal = GROUNDS["grass"] * optics.E_SUN * optics.QE
print("\nshare of a no-filter mono pixel's grass signal coming from >700 nm (NIR): "
      f"{100 * grass_signal[LAM > 700].sum() / grass_signal.sum():.0f}%")
