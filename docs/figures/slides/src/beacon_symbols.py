"""Presentation visuals: active LED beacon and passive retroreflective beacon (top-down lid layouts).

Geometry is the simulated design from dbvf_marker_compare (REPORT sections 3.5, 3.6, 11.5, 12.1):
LEDs / tape discs at A(-14,-14) B(14,-14) C(14,14) D(-14,5) E(-3,14) cm on a 40 cm matte-black lid,
inside a 30x30 cm marker area, with a 20 cm tag36h11 (quiet zone included) in the centre.
"""
import sys
from pathlib import Path

import cv2
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Circle, FancyArrowPatch, Polygon, Rectangle, Wedge
import numpy as np

out = Path(sys.argv[1])
out.mkdir(parents=True, exist_ok=True)

LAYOUT = {"A": (-14, -14), "B": (14, -14), "C": (14, 14), "D": (-14, 5), "E": (-3, 14)}
LID, AREA, TAG_OUTER = 40.0, 30.0, 20.0
INK, MUTED, GRID = "#1f2328", "#57606a", "#d0d7de"
RED, RED_GLOW = "#d1242f", "#ff8182"
plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 11})

tag_dict = cv2.aruco.getPredefinedDictionary(cv2.aruco.DICT_APRILTAG_36h11)
TAG = cv2.aruco.generateImageMarker(tag_dict, 7, 8 * 40)  # 8x8 cells incl. black border


def draw_lid(ax, title, subtitle):
    """Common lid: matte-black square, dashed 30x30 marker area, centred tag, scale bar."""
    ax.add_patch(Rectangle((-LID / 2, -LID / 2), LID, LID, facecolor="#24292f", edgecolor=INK, lw=1.5, zorder=1))
    ax.add_patch(Rectangle((-AREA / 2, -AREA / 2), AREA, AREA, fill=False, ls=(0, (4, 3)),
                           edgecolor="#8c959f", lw=1.0, zorder=2))
    ax.add_patch(Rectangle((-TAG_OUTER / 2, -TAG_OUTER / 2), TAG_OUTER, TAG_OUTER, facecolor="white",
                           edgecolor="none", zorder=2))
    s = TAG_OUTER * 0.8
    ax.imshow(TAG, cmap="gray", extent=(-s / 2, s / 2, s / 2, -s / 2), zorder=3, interpolation="nearest")
    # scale bar (10 cm) under the lid
    y = LID / 2 + 4
    ax.plot([-LID / 2, -LID / 2 + 10], [y, y], color=INK, lw=2.5, solid_capstyle="butt")
    ax.text(-LID / 2 + 5, y + 2.6, "10 cm", ha="center", va="center", fontsize=9, color=MUTED)
    ax.text(AREA / 2, -AREA / 2 - 1.2, "30 × 30 cm marker area", ha="right", va="bottom", fontsize=8.5,
            color="#8c959f")
    ax.text(0, TAG_OUTER / 2 + 1.0, "20 cm tag36h11", ha="center", va="top", fontsize=8.5, color="#8c959f")
    ax.set_xlim(-LID / 2 - 3, LID / 2 + 3)
    ax.set_ylim(LID / 2 + 8, -LID / 2 - 9)
    ax.set_aspect("equal")
    ax.axis("off")
    ax.text(-LID / 2 - 3, -LID / 2 - 7.5, title, fontsize=17, fontweight="bold", color=INK, va="bottom")
    ax.text(-LID / 2 - 3, -LID / 2 - 4.2, subtitle, fontsize=10.5, color=MUTED, va="bottom")


def label_points(ax, color):
    for k, (x, y) in LAYOUT.items():
        dx = 2.6 if x > 0 else -2.6
        dy = -2.6 if y < 0 else 2.6
        if k == "D":
            dx, dy = -3.0, 0
        if k == "E":
            dx, dy = 0, 3.0
        ax.text(x + dx, y + dy, k, ha="center", va="center", fontsize=10, fontweight="bold", color=color, zorder=6)


def notes(ax, lines, x=0.0, y=1.0):
    ax.axis("off")
    yy = y
    for head, body in lines:
        ax.text(x, yy, head, transform=ax.transAxes, fontsize=11.5, fontweight="bold", color=INK, va="top")
        ax.text(x, yy - 0.055, body, transform=ax.transAxes, fontsize=10, color=MUTED, va="top", linespacing=1.35)
        yy -= 0.055 + 0.045 * (body.count("\n") + 1) + 0.04


# ------------------------------------------------------------------ 1. active LED beacon
fig = plt.figure(figsize=(13.33, 7.5), dpi=150)  # 16:9 slide
ax = fig.add_axes([0.03, 0.05, 0.47, 0.88])
draw_lid(ax, "Active LED beacon", "Top-down view of the payload lid (powered payload)")
for k, (x, y) in LAYOUT.items():
    for r, a in ((3.2, 0.10), (2.3, 0.18), (1.6, 0.35)):
        ax.add_patch(Circle((x, y), r, color=RED_GLOW, alpha=a, lw=0, zorder=4))
    ax.add_patch(Circle((x, y), 0.9, facecolor=RED, edgecolor="white", lw=0.8, zorder=5))
label_points(ax, "#ffd8d3")

nx = fig.add_axes([0.53, 0.33, 0.44, 0.6])
notes(nx, [
    ("5 × 660 nm deep-red LEDs", "≥ 50 mW/sr each toward the camera (design driver for 100).\nNo camera filter needed; a later 660 nm bandpass adds 7-29× contrast."),
    ("Asymmetric layout", "A, B, C on corners; D and E pulled off the 4th corner.\nNo rotation maps it onto itself → unique labels and yaw."),
    ("All LEDs blink one code word", "Identity (256 IDs) + glint rejection: a spot must follow the\ncode for 3 on/off transitions before it counts (K = 3)."),
    ("20 cm tag in the centre", "Final approach (1-3 m) and a second, independent cue.\nLEDs stay on the black lid, never in the tag's white border."),
])

# blink-code strip
bx = fig.add_axes([0.53, 0.07, 0.44, 0.2])
sync = [1, 1, 1, 0, 0, 0]
bits = [1, 0, 1, 1, 0, 0, 1, 0]
par = [sum(bits) % 2]
slots = sync + [s for b in bits + par for s in ((1, 0) if b else (0, 1))]
t = np.arange(len(slots) + 1)
bx.step(t, slots + [slots[-1]], where="post", color=RED, lw=2.2)
bx.fill_between(t, slots + [slots[-1]], step="post", color=RED_GLOW, alpha=0.35)
bx.axvspan(0, 6, color="#eaeef2", zorder=0)
bx.axvspan(22, 24, color="#fff8c5", zorder=0)
bx.text(3, 1.32, "sync", ha="center", fontsize=9, color=MUTED)
bx.text(14, 1.32, "8 ID bits (Manchester: 1 = ON·OFF, 0 = OFF·ON)", ha="center", fontsize=9, color=MUTED)
bx.text(23, 1.32, "parity", ha="center", fontsize=9, color=MUTED)
bx.set_ylim(-0.25, 1.55)
bx.set_xlim(0, 24)
bx.set_yticks([0, 1], ["off", "on"])
bx.set_xticks([0, 6, 12, 18, 24], ["0", "120", "240", "360", "480 ms"])
for s in ("top", "right"):
    bx.spines[s].set_visible(False)
bx.set_title("One code word: 24 slots × 20 ms (2 camera frames) = 0.48 s", fontsize=10.5, loc="left", color=INK)
fig.savefig(out / "beacon_led.png", dpi=150, facecolor="white")
fig.savefig(out / "beacon_led.svg", facecolor="white")
plt.close(fig)

# ------------------------------------------------------------------ 2. passive retroreflective beacon
fig = plt.figure(figsize=(13.33, 7.5), dpi=150)
ax = fig.add_axes([0.03, 0.05, 0.47, 0.88])
draw_lid(ax, "Passive retroreflective beacon", "Top-down view of the payload lid (no power on the payload)")
for k, (x, y) in LAYOUT.items():
    ax.add_patch(Circle((x, y), 2.0, facecolor="#d8dee4", edgecolor="#f6f8fa", lw=1.2, zorder=4))
    # prismatic cube-corner texture hint
    for a in range(0, 360, 60):
        r = np.radians(a)
        ax.plot([x, x + 1.8 * np.cos(r)], [y, y + 1.8 * np.sin(r)], color="#afb8c1", lw=0.6, zorder=5)
    ax.add_patch(Circle((x, y), 0.55, facecolor="white", edgecolor="none", zorder=6))
label_points(ax, "#d0d7de")

nx = fig.add_axes([0.53, 0.40, 0.44, 0.53])
notes(nx, [
    ("5 × Ø4 cm diamond-grade tape discs", "Prismatic sheeting (ASTM D4956 Type XI) at the LED layout.\nGlass-bead (engineering) tape is too weak above ~3 m."),
    ("Lit from the drone, not the payload", "~10 W optical 850 nm ring light around the lens, ±30° beam.\nIt blinks; ON−OFF differencing on its known phase cancels sunlight."),
    ("Identity", "Layout geometry alone: 540-2500 distinguishable layouts,\nor the tag ID in the payload's end face."),
    ("Known blind spot", "Sun within ~10° behind the drone: the tape retroreflects the sun\nin every frame and vanishes from the difference. The tag covers it."),
])

# side schematic: drone light -> tape -> back to lens
sx = fig.add_axes([0.55, 0.05, 0.42, 0.33])
sx.set_xlim(0, 10)
sx.set_ylim(0, 4.2)
sx.axis("off")
sx.add_patch(Rectangle((1.2, 3.35), 1.6, 0.35, facecolor="#57606a", edgecolor="none"))
sx.plot([0.4, 1.2], [3.6, 3.6], color="#57606a", lw=3)
sx.plot([2.8, 3.6], [3.6, 3.6], color="#57606a", lw=3)
sx.add_patch(Rectangle((1.85, 3.12), 0.3, 0.23, facecolor=INK))
sx.add_patch(Rectangle((1.6, 3.18), 0.18, 0.12, facecolor="#bf3989"))
sx.add_patch(Rectangle((2.22, 3.18), 0.18, 0.12, facecolor="#bf3989"))
sx.add_patch(Polygon([[1.7, 3.15], [0.6, 0.55], [3.4, 0.55], [2.3, 3.15]], closed=True,
                     facecolor="#bf3989", alpha=0.10, edgecolor="none"))
sx.add_patch(Rectangle((0.5, 0.3), 3.0, 0.25, facecolor="#24292f"))
sx.add_patch(Rectangle((1.75, 0.55), 0.5, 0.06, facecolor="#d8dee4"))
sx.add_patch(FancyArrowPatch((2.31, 3.12), (2.06, 0.62), arrowstyle="-|>", mutation_scale=10, color="#bf3989", lw=1.4))
sx.add_patch(FancyArrowPatch((1.97, 0.62), (1.97, 3.1), arrowstyle="-|>", mutation_scale=10, color="#0969da", lw=1.4))
sx.text(3.9, 3.45, "ring light around the lens\n(light and camera almost co-located)", fontsize=9, color=MUTED, va="center")
sx.text(3.9, 1.9, "tape sends the light straight back\nto its source: the observation angle\nmust stay small (≤ ~0.5°)", fontsize=9, color=MUTED, va="center")
sx.text(3.9, 0.45, "payload lid: works to 12 m in the simulation", fontsize=9, color=MUTED, va="center")
sx.text(0.0, 4.15, "How it lights up", fontsize=10.5, color=INK, va="top")
fig.savefig(out / "beacon_retro.png", dpi=150, facecolor="white")
fig.savefig(out / "beacon_retro.svg", facecolor="white")
plt.close(fig)
print("wrote", sorted(p.name for p in out.glob("beacon_*")))
