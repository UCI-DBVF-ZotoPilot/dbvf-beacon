"""Tracked confirmation video from a stream_detect.py output (any clip length).

Panels (1280x720, real time at the clip's frame rate):
  left    raw frame (rotated to the phone's upright view by default) with a box that
          follows the detected point through the motion: RED = predicted ON, GRAY = OFF
  top     stabilized 35x35 crop around the point, x8: [raw | 100 ms average |
          average minus running mean, x4]
  middle  live trace: the point's local high-passed brightness (white) and the
          predicted square wave (red)
  right   phase-folded average so far (20 bins over one blink period): for a faint or
          fast beacon single frames show little, but the square wave emerges as cycles
          accumulate; for a non-beacon it stays flat
usage: render_track.py CLIP STREAM_OUT x y freq first_on_s [--start S] [--dur S]
                       [--rotate cw|none] [--label TEXT] [--out FILE]
"""
import argparse
import sys
from pathlib import Path

import av
import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import codes  # noqa: E402
import stream_detect as sd  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("clip")
ap.add_argument("sout")
ap.add_argument("x", type=float)
ap.add_argument("y", type=float)
ap.add_argument("freq", type=float)
ap.add_argument("first_on", type=float)
ap.add_argument("--start", type=float, default=0.0, help="seconds into the stream_detect window")
ap.add_argument("--dur", type=float, default=12.0)
ap.add_argument("--rotate", default="cw", choices=["cw", "none"])
ap.add_argument("--label", default="")
ap.add_argument("--out", default=None)
ap.add_argument("--chips", default=None, help="code(s) as 0/1 strings, comma-separated (summed); overrides freq/first_on")
ap.add_argument("--chip-rate", type=float, default=25.0)
ap.add_argument("--phases", default=None, help="code phase(s) in periods, comma-separated")
a = ap.parse_args()
sout = Path(a.sout)
Hs = np.load(sout / "homographies.npy")
flows = np.load(sout / "tile_flow_halfres.npy")          # 1/8 res, full-res px
tt = np.load(sout / "t.npy")
import json  # noqa: E402
w0 = json.load(open(sout / "summary.json"))["window"][0]
t_all, W, H = sd.probe(a.clip)
base = int(np.searchsorted(t_all, w0))                   # first frame of the stream_detect window
k0 = int(np.searchsorted(tt, a.start))
k1 = min(len(tt), int(np.searchsorted(tt, a.start + a.dur)))
FD = 8
Ht_, Wt_ = flows.shape[-2:]
tx = int(round(min(max((a.x - 3.5) / FD, 0), Wt_ - 1)))
ty = int(round(min(max((a.y - 3.5) / FD, 0), Ht_ - 1)))
Hinv = np.linalg.inv(Hs)
C = 17
cy, cx = np.mgrid[-C:C + 1, -C:C + 1].astype(np.float32)
phi = a.first_on * a.freq
if a.chips:                                   # coded beacon: predicted level from the code(s)
    waves = [codes.Waveform([int(c) for c in ch], a.chip_rate, phase=float(ph))
             for ch, ph in zip(a.chips.split(","), a.phases.split(","))]
    PERIOD = waves[0].period

    def level(t):
        return float(np.mean([w.level(np.array([t]))[0] for w in waves]))

    def phase_of(t):
        return (t / PERIOD) % 1.0
else:
    PERIOD = 1.0 / a.freq

    def level(t):
        return 1.0 if ((t * a.freq - phi) % 1.0) < 0.5 else 0.0

    def phase_of(t):
        return (t * a.freq - phi) % 1.0
out_path = Path(a.out) if a.out else sout / f"track_{int(a.x)}_{int(a.y)}_{a.freq:g}Hz_{a.start:g}s.mp4"
cont = av.open(str(out_path), "w")
vs = cont.add_stream("libx264", rate=100)
vs.options = {"crf": "18", "preset": "medium", "threads": "4"}
vs.width, vs.height, vs.pix_fmt = 1280, 720, "yuv420p"

nb = 20 if not a.chips else min(len(a.chips.split(",")[0]), 63)
tmpl = np.array([level((j + 0.5) / nb * PERIOD) for j in range(nb)])   # predicted level per phase bin
fold_sum = np.zeros(nb)
fold_cnt = np.zeros(nb)
trace = []
ema = None
smooth_buf = []
TS = 35 * 7          # tile size 245


def tile(img, scale=7):
    im = np.clip(img, 0, 255).astype(np.uint8)
    if a.rotate == "cw":
        im = cv2.rotate(im, cv2.ROTATE_90_CLOCKWISE)
    im = cv2.resize(im, None, fx=scale, fy=scale, interpolation=cv2.INTER_NEAREST)
    c = C * scale + scale // 2
    for p, q in (((c - 36, c), (c - 12, c)), ((c + 12, c), (c + 36, c)), ((c, c - 36), (c, c - 12)), ((c, c + 12), (c, c + 36))):
        cv2.line(im, p, q, (0, 255, 255), 1)
    return im


for k, fr in sd.prefetch(sd.frames(a.clip, base + k0, base + k1, fmt="bgr24")):
    i = k - base
    t = tt[i]
    lv = level(t)
    on = lv >= 0.5
    fx, fy = flows[i, :, ty, tx].astype(np.float32)
    px, py = a.x + cx + fx, a.y + cy + fy
    h = Hinv[i]
    den = h[2, 0] * px + h[2, 1] * py + h[2, 2]
    sx = ((h[0, 0] * px + h[0, 1] * py + h[0, 2]) / den).astype(np.float32)
    sy = ((h[1, 0] * px + h[1, 1] * py + h[1, 2]) / den).astype(np.float32)
    crop = cv2.remap(fr, sx, sy, cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT).astype(np.float32)
    lum = crop @ np.array([0.114, 0.587, 0.299], np.float32)
    val = float((lum - cv2.GaussianBlur(lum, (0, 0), 4))[C - 1:C + 2, C - 1:C + 2].mean())
    trace.append((t, val, lv))
    b = int(phase_of(t) * nb) % nb
    fold_sum[b] += val
    fold_cnt[b] += 1
    smooth_buf.append(crop)
    if len(smooth_buf) > 10:
        smooth_buf.pop(0)
    avg = np.mean(smooth_buf, 0)
    ema = avg.copy() if ema is None else 0.98 * ema + 0.02 * avg
    # ---- canvas
    canvas = np.full((720, 1280, 3), 24, np.uint8)
    disp = fr.copy()
    X, Y = int(sx[C, C]), int(sy[C, C])
    inside = 0 <= X < W and 0 <= Y < H
    col = (0, 0, 255) if on else (160, 160, 160)
    if inside:
        cv2.rectangle(disp, (X - 24, Y - 24), (X + 24, Y + 24), col, 3)
    if a.rotate == "cw":
        disp = cv2.rotate(disp, cv2.ROTATE_90_CLOCKWISE)
    sc = 700 / disp.shape[0]
    disp = cv2.resize(disp, (int(disp.shape[1] * sc), 700))
    canvas[10:710, 10:10 + disp.shape[1]] = disp
    x0 = 20 + disp.shape[1]
    tiles = [tile(crop), tile(avg), tile(128 + 4 * (avg - ema))]
    for j, (tl, lab) in enumerate(zip(tiles, ["stabilized raw", "100 ms average", "avg - running mean x4"])):
        xo = x0 + j * (TS + 6)
        if xo + TS > 1275:
            break
        canvas[10:10 + TS, xo:xo + TS] = tl[:TS, :TS]
        cv2.putText(canvas, lab, (xo + 4, 10 + TS + 18), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (230, 230, 230), 1)
    yb = 10 + TS + 50
    cv2.putText(canvas, ("PREDICTED: ON" if on else "PREDICTED: off") + ("" if inside else "   (point outside frame)"),
                (x0, yb), cv2.FONT_HERSHEY_SIMPLEX, 0.9, col, 2)
    rate_txt = f"code {len(waves[0].chips)} chips @ {a.chip_rate:g}/s" if a.chips else f"f = {a.freq:.4f} Hz"
    cv2.putText(canvas, f"t = {t:6.2f} s   {rate_txt}   {a.label}", (x0, yb + 28),
                cv2.FONT_HERSHEY_SIMPLEX, 0.55, (230, 230, 230), 1)
    # trace (last 2 s or 8 periods, whichever is shorter)
    span = min(2.0, 8 * PERIOD)
    gx0, gx1, gy0, gy1 = x0, x0 + 470, yb + 45, 705
    cv2.rectangle(canvas, (gx0, gy0), (gx1, gy1), (70, 70, 70), 1)
    rec = [r for r in trace if r[0] >= t - span]
    if len(rec) > 1:
        ts_ = np.array([r[0] for r in rec])
        vs_ = np.array([r[1] for r in rec])
        os_ = np.array([r[2] for r in rec])
        allv = np.array([r[1] for r in trace[-1000:]])
        lo, hi = np.percentile(allv, 2), np.percentile(allv, 98)
        xs = gx0 + (ts_ - (t - span)) / span * (gx1 - gx0)
        ys = gy1 - 8 - (vs_ - lo) / (hi - lo + 1e-6) * (gy1 - gy0 - 50)
        sq = gy0 + 34 - 24 * os_
        cv2.polylines(canvas, [np.stack([xs, sq], 1).astype(np.int32)], False, (0, 0, 255), 2)
        cv2.polylines(canvas, [np.stack([xs, np.clip(ys, gy0, gy1)], 1).astype(np.int32)], False, (255, 255, 255), 1)
    cv2.putText(canvas, "red: predicted ON/off   white: point brightness", (gx0 + 4, gy1 - 4),
                cv2.FONT_HERSHEY_SIMPLEX, 0.4, (200, 200, 200), 1)
    # folded average
    fx0, fx1 = gx1 + 12, 1272
    cv2.rectangle(canvas, (fx0, gy0), (fx1, gy1), (70, 70, 70), 1)
    m = fold_sum / np.maximum(fold_cnt, 1)
    if fold_cnt.min() > 0:
        lo, hi = m.min(), m.max()
        bw = (fx1 - fx0 - 8) / nb
        for j in range(nb):
            hgt = (m[j] - lo) / (hi - lo + 1e-6) * (gy1 - gy0 - 50)
            c2 = (0, 0, 200) if tmpl[j] >= 0.5 else (120, 120, 120)
            cv2.rectangle(canvas, (int(fx0 + 4 + j * bw), int(gy1 - 22 - hgt)), (int(fx0 + 4 + (j + 1) * bw) - 1, gy1 - 22), c2, -1)
        n_cyc = int((t - tt[k0]) / PERIOD)
        step = m[tmpl >= 0.5].mean() - m[tmpl < 0.5].mean()
        cv2.putText(canvas, f"folded, {n_cyc} {'periods' if a.chips else 'cycles'}: ON-OFF {step:+.2f} DN", (fx0 + 4, gy0 + 16),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.42, (230, 230, 230), 1)
    cv2.putText(canvas, "red = predicted ON " + ("chips" if a.chips else "half"), (fx0 + 4, gy1 - 6), cv2.FONT_HERSHEY_SIMPLEX, 0.4, (200, 200, 200), 1)
    vf = av.VideoFrame.from_ndarray(canvas, format="bgr24")
    for p in vs.encode(vf):
        cont.mux(p)
for p in vs.encode():
    cont.mux(p)
cont.close()
print("wrote", out_path)
