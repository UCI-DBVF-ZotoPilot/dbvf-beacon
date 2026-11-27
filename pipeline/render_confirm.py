"""Blob extent + annotated confirmation video for the LED candidate.

Panels (1280x720 @ 100 fps, real time):
  left   raw frame (scaled) with a box that follows the LED through the sway;
         box is RED when the detector predicts ON, GRAY when OFF
  right  stabilized 34x34 crop around the LED, rotated to the user's snapshot
         orientation, x10:  [raw | 100 ms average | 100 ms avg minus clip mean, x4]
  bottom live trace of the LED pixel signal with the predicted square wave
usage: render_confirm.py WORK x y f firstON_s
"""
import sys
from pathlib import Path

import av
import cv2
import numpy as np

work = Path(sys.argv[1])
X, Y = int(sys.argv[2]), int(sys.argv[3])
FREQ, FIRST_ON = float(sys.argv[4]), float(sys.argv[5])
bgr = np.load(work / "bgr.npy", mmap_mode="r")
Hs = np.load(work / "homographies.npy")
flow = np.load(work / "flow_half.npy", mmap_mode="r")
st = np.load(work / "gpu" / "stack_hp.npy", mmap_mode="r")
t = np.load(work / "t.npy")
tt = t - t[0]
F, H, W, _ = bgr.shape
phi = FIRST_ON * FREQ
on = ((tt * FREQ - phi) % 1.0) < 0.5

# ---------- spatial extent of the blinking region (on-off amplitude map)
R = 16
win = np.asarray(st[:, :3, Y - R:Y + R + 1, X - R:X + R + 1], np.float32).mean(1)  # gray HP
amp = win[on].mean(0) - win[~on].mean(0)
noise = np.median(np.abs(amp - np.median(amp))) * 1.4826
pk = amp[R, R]
yy, xx = np.nonzero(amp > 0.5 * amp.max())
print(f"on-off amplitude map around ({X},{Y}): peak {amp.max():.1f} DN at "
      f"({X + np.unravel_index(amp.argmax(), amp.shape)[1] - R},{Y + np.unravel_index(amp.argmax(), amp.shape)[0] - R}), "
      f"robust noise {noise:.2f} DN -> peak/noise {amp.max()/noise:.0f}")
print(f"pixels above half-max: {len(yy)}; bbox x {X+xx.min()-R}..{X+xx.max()-R}, y {Y+yy.min()-R}..{Y+yy.max()-R}")
print(f"pixels above 5x noise: {(amp > 5*noise).sum()}, below -5x noise: {(amp < -5*noise).sum()}")
print("amplitude (DN), 9x9 around the point, rows = y:")
for dy in range(-4, 5):
    print(f"  y={Y+dy}: " + " ".join(f"{amp[R+dy, R+dx]:5.1f}" for dx in range(-4, 5)))
a8 = np.clip(128 + amp * (127 / max(abs(amp).max(), 1e-3)), 0, 255).astype(np.uint8)
cv2.imwrite(str(work / "led_amp_map_x12.png"),
            cv2.resize(cv2.rotate(cv2.applyColorMap(a8, cv2.COLORMAP_TWILIGHT_SHIFTED), cv2.ROTATE_90_CLOCKWISE),
                       None, fx=12, fy=12, interpolation=cv2.INTER_NEAREST))

# blob-summed signal (pixels above half max) for the trace
blob = amp > 0.5 * amp.max()
sig = win[:, blob].mean(1)
sig = sig - np.convolve(sig, np.ones(151) / 151, mode="same")  # remove slow drift for display

# ---------- stabilized crop per frame (real pixels, not high-passed)
C = 17  # half size -> 35x35
cy, cx = np.mgrid[Y - C:Y + C + 1, X - C:X + C + 1].astype(np.float32)
crops = np.zeros((F, 2 * C + 1, 2 * C + 1, 3), np.float32)
pos = np.zeros((F, 2))
for i in range(F):
    fl = np.asarray(flow[i], np.float32)
    fx = cv2.resize(fl[..., 0], (W, H))[Y - C:Y + C + 1, X - C:X + C + 1]
    fy = cv2.resize(fl[..., 1], (W, H))[Y - C:Y + C + 1, X - C:X + C + 1]
    px, py = cx + fx, cy + fy
    h = np.linalg.inv(Hs[i])
    d = h[2, 0] * px + h[2, 1] * py + h[2, 2]
    sx = ((h[0, 0] * px + h[0, 1] * py + h[0, 2]) / d).astype(np.float32)
    sy = ((h[1, 0] * px + h[1, 1] * py + h[1, 2]) / d).astype(np.float32)
    crops[i] = cv2.remap(np.asarray(bgr[i]), sx, sy, cv2.INTER_LINEAR)
    pos[i] = sx[C, C], sy[C, C]
cmean = crops.mean(0)
ker = np.ones(10) / 10
smooth = np.apply_along_axis(lambda v: np.convolve(v, ker, mode="same"), 0, crops.reshape(F, -1)).reshape(crops.shape)
cv2.imwrite(str(work / "led_on_off_x12.png"), np.hstack([
    cv2.resize(cv2.rotate(np.clip(crops[on].mean(0), 0, 255).astype(np.uint8), cv2.ROTATE_90_CLOCKWISE), None, fx=12, fy=12, interpolation=cv2.INTER_NEAREST),
    np.full((420, 12, 3), 255, np.uint8),
    cv2.resize(cv2.rotate(np.clip(crops[~on].mean(0), 0, 255).astype(np.uint8), cv2.ROTATE_90_CLOCKWISE), None, fx=12, fy=12, interpolation=cv2.INTER_NEAREST)]))


def crop_tile(img, scale=8):
    im = cv2.rotate(np.clip(img, 0, 255).astype(np.uint8), cv2.ROTATE_90_CLOCKWISE)
    im = cv2.resize(im, None, fx=scale, fy=scale, interpolation=cv2.INTER_NEAREST)
    # crosshair at the detected pixel (centre), leaving the pixel itself visible
    c = C * scale + scale // 2
    for a, b in (((c - 40, c), (c - 12, c)), ((c + 12, c), (c + 40, c)), ((c, c - 40), (c, c - 12)), ((c, c + 12), (c, c + 40))):
        cv2.line(im, a, b, (0, 255, 255), 1)
    return im


# ---------- video
out_path = work / "led_confirm_100fps.mp4"
cont = av.open(str(out_path), "w")
try:
    vs = cont.add_stream("libx264", rate=100)
    vs.options = {"crf": "14", "preset": "medium"}
except Exception:
    vs = cont.add_stream("mpeg4", rate=100)
    vs.bit_rate = 40_000_000
vs.width, vs.height, vs.pix_fmt = 1280, 720, "yuv420p"
TS = 280  # tile size (35 px * 8)
span = 2.0  # seconds of trace shown
s_lo, s_hi = np.percentile(sig, 1), np.percentile(sig, 99)
for i in range(F):
    canvas = np.full((720, 1280, 3), 24, np.uint8)
    fr = np.asarray(bgr[i]).copy()
    x, y = pos[i]
    col = (0, 0, 255) if on[i] else (160, 160, 160)
    cv2.rectangle(fr, (int(x) - 22, int(y) - 22), (int(x) + 22, int(y) + 22), col, 3)
    fr = cv2.rotate(fr, cv2.ROTATE_90_CLOCKWISE)  # 720x1280 portrait, same orientation as snapshot
    fr = cv2.resize(fr, (int(720 * 0.5625 * 0.86), int(1280 * 0.5625 * 0.86)))  # ~348x619
    canvas[10:10 + fr.shape[0], 10:10 + fr.shape[1]] = fr
    x0 = 10 + fr.shape[1] + 12
    tiles = [crop_tile(crops[i]), crop_tile(smooth[i]), crop_tile(128 + 4 * (smooth[i] - cmean))]
    labels = ["stabilized raw", "100 ms average", "avg - mean, x4"]
    for k, (tile, lab) in enumerate(zip(tiles, labels)):
        xo = x0 + k * (TS + 8)
        if xo + TS > 1280:
            break
        canvas[10:10 + TS, xo:xo + TS] = tile[:TS, :TS]
        cv2.putText(canvas, lab, (xo + 6, 10 + TS + 22), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (230, 230, 230), 1)
    # state banner
    cv2.putText(canvas, "PREDICTED: ON" if on[i] else "PREDICTED: off", (x0, 360),
                cv2.FONT_HERSHEY_SIMPLEX, 1.1, col, 3)
    cv2.putText(canvas, f"t = {tt[i]:5.2f} s   frame {i:3d}   f = {FREQ:.3f} Hz, first ON {FIRST_ON:.2f} s",
                (x0, 400), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (230, 230, 230), 1)
    # trace strip
    gx0, gx1, gy0, gy1 = x0, 1270, 430, 710
    cv2.rectangle(canvas, (gx0, gy0), (gx1, gy1), (70, 70, 70), 1)
    lo = max(0, i - int(span * 100))
    js = np.arange(lo, i + 1)
    if len(js) > 1:
        xs = gx0 + (js - (i - span * 100)) / (span * 100) * (gx1 - gx0)
        ys = gy1 - 10 - (sig[js] - s_lo) / (s_hi - s_lo + 1e-6) * (gy1 - gy0 - 60)
        sq = np.where(on[js], gy0 + 12, gy0 + 40)
        cv2.polylines(canvas, [np.stack([xs, sq], 1).astype(np.int32)], False, (0, 0, 255), 2)
        cv2.polylines(canvas, [np.stack([xs, ys], 1).astype(np.int32)], False, (255, 255, 255), 1)
    cv2.putText(canvas, "red = predicted ON/off, white = LED-blob brightness (drift removed)",
                (gx0 + 6, gy1 - 6), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (200, 200, 200), 1)
    frame = av.VideoFrame.from_ndarray(canvas, format="bgr24")
    for p in vs.encode(frame):
        cont.mux(p)
for p in vs.encode():
    cont.mux(p)
cont.close()
print("wrote", out_path, "codec", vs.codec_context.name)
