"""Presentation visual: the offline LED-detection pipeline (dbvf_beacon_detect), one 16:9 slide."""
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch

out = Path(sys.argv[1])
INK, MUTED = "#1f2328", "#57606a"
plt.rcParams.update({"font.family": "DejaVu Sans"})

fig = plt.figure(figsize=(13.33, 7.5), dpi=150)
ax = fig.add_axes([0, 0, 1, 1])
ax.set_xlim(0, 16)
ax.set_ylim(0, 9)
ax.axis("off")
ax.text(0.6, 8.35, "Finding a blinking LED in shaky video", fontsize=20, fontweight="bold", color=INK)
ax.text(0.6, 7.85, "Offline pipeline, validated on a hand-held 1280×720 @ 100 fps clip: red LED at ~37 ft, ~2×2 px, invisible to the eye",
        fontsize=11, color=MUTED)

steps = [
    ("1  Check timing", "every frame 10.000 ms\n(sensor timestamps),\n0 dropped frames", "#ddf4ff", "#0969da"),
    ("2  Remove the sway", "match features →\nhomography + dense\noptical flow → each\npixel = one ground spot", "#ddf4ff", "#0969da"),
    ("3  Isolate points", "subtract a blurred\ncopy (spatial\nhigh-pass)", "#ddf4ff", "#0969da"),
    ("4  Every pixel:\n\"blinking at 1 Hz?\"", "fit an on/off square\nwave at 50 phases,\n0.97-1.03 Hz, minus\ndrift + codec effects", "#fff8c5", "#9a6700"),
    ("5  Check decoys", "same test at\n0.71-1.53 Hz; keep\npixels that win only\nat the LED's rate", "#fff8c5", "#9a6700"),
    ("6  Verify winner", "fold the signal,\nper-cycle check,\nkeyframe test,\ntracked video", "#dafbe1", "#1a7f37"),
]
x0, w, h, gap, y = 0.6, 2.3, 2.3, 0.28, 4.4
for i, (head, body, fc, ec) in enumerate(steps):
    x = x0 + i * (w + gap)
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.02,rounding_size=0.15", fc=fc, ec=ec, lw=1.4))
    ax.text(x + 0.15, y + h - 0.18, head, fontsize=10.5, fontweight="bold", color=INK, va="top")
    ax.text(x + 0.15, y + h - (0.95 if "\n" in head else 0.65), body, fontsize=9.2, color=MUTED, va="top",
            linespacing=1.35)
    if i < len(steps) - 1:
        ax.add_patch(FancyArrowPatch((x + w + 0.02, y + h / 2), (x + w + gap - 0.02, y + h / 2),
                                     arrowstyle="-|>", mutation_scale=12, color="#8c959f", lw=1.2))
ax.text(x0 + 1.5 * (w + gap), y - 0.35, "CPU: ~4 min per clip", ha="center", fontsize=9.5, color=MUTED)
ax.text(x0 + 4.0 * (w + gap), y - 0.35, "GPU (RTX 5080): ~30 s per 7.5 s clip, was ~10 min on CPU", ha="center",
        fontsize=9.5, color=MUTED)

# results row
res = [
    ("Found it", "#1 by margin over decoys in the whole\nframe, before being told where to look;\nconfirmed against a photo"),
    ("How strong", "~13 brightness levels, 18× local noise;\nclean in all 7 cycles"),
    ("What hurt", "phone encoder: 8 Mbps + a keyframe every\n1 s (= the blink rate) erased most of it;\nthe red came through gray"),
    ("What we learned", "50 Mbps keeps ~75% (sweep); detect on\nbrightness, not colour; judge by margin\nover decoys, not raw score"),
]
for i, (head, body) in enumerate(res):
    x = 0.6 + i * 3.75
    ax.text(x, 3.1, head, fontsize=11.5, fontweight="bold", color=INK, va="top")
    ax.text(x, 2.6, body, fontsize=9.6, color=MUTED, va="top", linespacing=1.4)
ax.plot([0.6, 15.4], [3.45, 3.45], color="#d0d7de", lw=1)
ax.text(0.6, 0.55, "Next: the drone version is simpler: bright blinking LEDs (or tape / tag) → blob → blink-code check → angle → MAVLink LANDING_TARGET → ArduPilot precision landing",
        fontsize=10, color=INK)
fig.savefig(out / "pipeline_overview.png", dpi=150, facecolor="white")
fig.savefig(out / "pipeline_overview.svg", facecolor="white")
print("ok")
