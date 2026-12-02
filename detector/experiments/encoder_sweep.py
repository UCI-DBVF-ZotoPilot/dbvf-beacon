"""Offline encoder sweep: how much of a faint blinking LED survives each encoder setting?

Synthetic LEDs of known amplitude are injected into the decoded frames of a
real (swaying) clip at fixed scene points. Each one is placed through the clip's
own homography + flow, so it sways exactly like a real object. The clip is then
re-encoded with each setting, decoded, and the LED is measured with the same
regression matched filter as gpu_detect.py.

PC encoders (x264, NVENC) are proxies for the phone's Qualcomm encoder: use
the TRENDS (bitrate, GOP, intra, chroma), then confirm on the phone with the
lab encoder_* launch extras. The base clip is itself already compressed, so
"none" (inject, no re-encode) is the best case this footage allows.

usage: encoder_sweep.py WORK [--only name,name] [--hz 1.0]
Needs decode.py, register.py and flow_cache.py outputs in WORK.
"""
import argparse
import io
import time
from pathlib import Path

import av
import cv2
import numpy as np

ap = argparse.ArgumentParser()
ap.add_argument("work")
ap.add_argument("--only", default=None)
ap.add_argument("--hz", type=float, default=1.0)
ap.add_argument("--avoid", type=int, nargs=2, default=[562, 320], help="real LED to stay away from (ref px)")
args = ap.parse_args()
work = Path(args.work)
bgr = np.load(work / "bgr.npy", mmap_mode="r")
t = np.load(work / "t.npy")
Hs = np.load(work / "homographies.npy")
flow = np.load(work / "flow_half.npy", mmap_mode="r")
F, H, W, _ = bgr.shape
tt = t - t[0]
Hinv = np.linalg.inv(Hs)
rng = np.random.default_rng(7)

# ---------------- injection sites: grass points that stay in view, away from the real LED
# "in view" = the site maps inside every frame with margin
cand = []
for y in range(130, 600, 45):
    for x in range(620, 1180, 45):
        if np.hypot(x - args.avoid[0], y - args.avoid[1]) < 80:
            continue
        p = np.einsum("fij,j->fi", Hinv, np.array([x, y, 1.0]))
        px, py = p[:, 0] / p[:, 2], p[:, 1] / p[:, 2]
        if px.min() > 24 and px.max() < W - 25 and py.min() > 24 and py.max() < H - 25:
            cand.append((x, y))
rng.shuffle(cand)
AMPS = [3.0, 6.0, 12.0]
COLORS = ["gray", "red"]
REPS = 2
sites = []
for a in AMPS:
    for c in COLORS:
        for r in range(REPS):
            x, y = cand.pop()
            sites.append(dict(x=x, y=y, amp=a, color=c, phase=float(rng.uniform(0, 1))))
print(f"{len(sites)} injection sites (of {len(cand) + len(sites)} candidates)")

SIG = 0.75  # px: ~2x2 core like the real LED
P = 16      # patch half-size for measurement
yy, xx = np.mgrid[-4:5, -4:5]


def site_raw_pos(i, s):
    fx, fy = np.asarray(flow[i, int(s["y"]) // 2, int(s["x"]) // 2], np.float32)
    p = Hinv[i] @ np.array([s["x"] + fx, s["y"] + fy, 1.0])
    return p[0] / p[2], p[1] / p[2]


def on_state(s):
    return ((tt * args.hz - s["phase"]) % 1.0) < 0.5


ON = [on_state(s) for s in sites]


def injected_frame(i):
    fr = np.asarray(bgr[i]).astype(np.float32)
    for k, s in enumerate(sites):
        if not ON[k][i]:
            continue
        x, y = site_raw_pos(i, s)
        ix, iy = int(round(x)), int(round(y))
        g = np.exp(-((xx + ix - x) ** 2 + (yy + iy - y) ** 2) / (2 * SIG ** 2))
        g *= s["amp"] / g.max()
        sl = fr[iy - 4:iy + 5, ix - 4:ix + 5]
        if s["color"] == "gray":
            sl += g[..., None]
        else:  # red LED: all energy in R (as a red LED would appear before chroma loss)
            sl[..., 2] += 3 * g  # 3x in R alone = same luma-ish energy budget as gray
    return np.clip(fr, 0, 255).astype(np.uint8)


# ---------------- encoders
ENC = [
    # name, codec, pix_fmt, bitrate, gop, options
    ("none", None, None, None, 100, {}),
    ("x264-base-8M-gop100", "libx264", "yuv420p", 8e6, 100, {"profile": "baseline", "preset": "fast"}),
    ("x264-base-20M-gop100", "libx264", "yuv420p", 20e6, 100, {"profile": "baseline", "preset": "fast"}),
    ("x264-base-50M-gop100", "libx264", "yuv420p", 50e6, 100, {"profile": "baseline", "preset": "fast"}),
    ("x264-base-8M-gop37", "libx264", "yuv420p", 8e6, 37, {"profile": "baseline", "preset": "fast"}),
    ("x264-base-50M-gop1", "libx264", "yuv420p", 50e6, 1, {"profile": "baseline", "preset": "fast"}),
    ("x264-444-50M-gop37", "libx264", "yuv444p", 50e6, 37, {"profile": "high444", "preset": "fast"}),
    ("nvenc-h264-8M-gop100", "h264_nvenc", "yuv420p", 8e6, 100, {"rc": "cbr", "preset": "p4", "profile": "baseline"}),
    ("nvenc-h264-20M-gop100", "h264_nvenc", "yuv420p", 20e6, 100, {"rc": "cbr", "preset": "p4", "profile": "baseline"}),
    ("nvenc-h264-50M-gop37", "h264_nvenc", "yuv420p", 50e6, 37, {"rc": "cbr", "preset": "p4", "profile": "high"}),
    ("nvenc-hevc-8M-gop100", "hevc_nvenc", "yuv420p", 8e6, 100, {"rc": "cbr", "preset": "p4"}),
    ("nvenc-hevc-20M-gop37", "hevc_nvenc", "yuv420p", 20e6, 37, {"rc": "cbr", "preset": "p4"}),
]
if args.only:
    keep = set(args.only.split(","))
    ENC = [e for e in ENC if e[0] in keep]


def encode_decode(name, codec, pix_fmt, rate, gop, opts):
    """Returns (list of decoded BGR frames, encoded bytes)."""
    if codec is None:
        return [injected_frame(i) for i in range(F)], 0
    buf = io.BytesIO()
    out = av.open(buf, "w", format="mp4")
    vs = out.add_stream(codec, rate=100)
    vs.width, vs.height, vs.pix_fmt = W, H, pix_fmt
    vs.bit_rate = int(rate)
    o = dict(opts)
    o["g"] = str(gop)
    o["bf"] = "0"
    if codec == "libx264":
        kb = int(rate / 1000)
        o["x264-params"] = (f"keyint={gop}:min-keyint={gop}:scenecut=0:nal-hrd=cbr:"
                            f"vbv-maxrate={kb}:vbv-bufsize={kb}")
    vs.options = o
    for i in range(F):
        vf = av.VideoFrame.from_ndarray(injected_frame(i), format="bgr24").reformat(format=pix_fmt)
        vf.pts = i
        for pkt in vs.encode(vf):
            out.mux(pkt)
    for pkt in vs.encode():
        out.mux(pkt)
    out.close()
    data = buf.getvalue()
    inp = av.open(io.BytesIO(data), "r")
    frames = [f.to_ndarray(format="bgr24") for f in inp.decode(video=0)]
    inp.close()
    return frames, len(data)


# ---------------- measurement
def patches(frames, s):
    """Stabilized (2P+1)^2 BGR patch per frame around the site (reference coords)."""
    cy, cx = np.mgrid[s["y"] - P:s["y"] + P + 1, s["x"] - P:s["x"] + P + 1].astype(np.float32)
    out = np.zeros((F, 2 * P + 1, 2 * P + 1, 3), np.float32)
    for i in range(F):
        fl = np.asarray(flow[i], np.float32)
        fx = cv2.remap(fl[..., 0], cx / 2, cy / 2, cv2.INTER_LINEAR)
        fy = cv2.remap(fl[..., 1], cx / 2, cy / 2, cv2.INTER_LINEAR)
        px, py = cx + fx, cy + fy
        h = Hinv[i]
        d = h[2, 0] * px + h[2, 1] * py + h[2, 2]
        sx = ((h[0, 0] * px + h[0, 1] * py + h[0, 2]) / d).astype(np.float32)
        sy = ((h[1, 0] * px + h[1, 1] * py + h[1, 2]) / d).astype(np.float32)
        out[i] = cv2.remap(frames[i], sx, sy, cv2.INTER_LINEAR)
    return out


def design(gop):
    span = tt[-1]
    fidx = np.arange(F)
    cols = [np.ones(F)] + [np.cos(np.pi * k * tt / span) for k in range(1, int(2 * span * 0.6) + 1)]
    if gop >= 3:
        cols += [((fidx % gop) == j).astype(float) for j in range(3)] + [(fidx % gop) / gop - 0.5]
    Q, _ = np.linalg.qr(np.stack(cols, 1))
    phis = np.arange(50) / 50
    S = np.stack([(((tt * args.hz - p) % 1.0) < 0.5).astype(float) for p in phis], 1)
    S = S - Q @ (Q.T @ S)
    return Q, S, F - Q.shape[1] - 1


def measure(pt, s, Q, S, dof):
    """z map (max over phase), true-phase amplitude at the centre for gray and red-chroma."""
    hp = pt - np.stack([cv2.GaussianBlur(pt[i], (0, 0), 4) for i in range(F)])
    gray = hp.mean(-1)
    chroma = hp[..., 2] - 0.5 * (hp[..., 0] + hp[..., 1])
    res = {}
    for nm, X in (("gray", gray), ("chroma", chroma)):
        Xf = X.reshape(F, -1)
        Xo = Xf - Q @ (Q.T @ Xf)
        Sn = S / np.linalg.norm(S, axis=0)
        C = Sn.T @ Xo
        var = np.maximum((Xo ** 2).sum(0)[None] - C ** 2, 1e-9) / dof
        z = (C / np.sqrt(var)).max(0).reshape(2 * P + 1, 2 * P + 1)
        # amplitude at the true phase (on - off), centre 3x3 max
        s_true = (((tt * args.hz - s["phase"]) % 1.0) < 0.5).astype(float)
        so = s_true - Q @ (Q.T @ s_true)
        a = (so @ Xo / (so @ so)).reshape(2 * P + 1, 2 * P + 1)
        rr = np.hypot(*np.mgrid[-P:P + 1, -P:P + 1])
        res[nm] = dict(zc=z[rr <= 1.5].max(), znull=z[rr >= 6], amp=a[rr <= 1.5].max())
    return res


rows = []
for name, codec, pix, rate, gop, opts in ENC:
    t0 = time.time()
    try:
        frames, nbytes = encode_decode(name, codec, pix, rate, gop, opts)
    except Exception as e:
        print(f"{name}: encoder failed: {e}")
        continue
    Q, S, dof = design(gop if codec else 100)
    per = []
    null_g = []
    for s in sites:
        r = measure(patches(frames, s), s, Q, S, dof)
        per.append((s, r))
        null_g.append(r["gray"]["znull"])
    thr = np.percentile(np.concatenate(null_g), 99.9)  # pooled local null, per encoder
    mbps = nbytes * 8 / tt[-1] / 1e6 if nbytes else float("nan")
    print(f"\n{name}: actual {mbps:.1f} Mbps, null z p99.9 = {thr:.1f}, {time.time()-t0:.0f}s")
    for a in AMPS:
        for c in COLORS:
            rs = [r for s, r in per if s["amp"] == a and s["color"] == c]
            zg = np.mean([r["gray"]["zc"] for r in rs])
            ag = np.mean([r["gray"]["amp"] for r in rs])
            ac = np.mean([r["chroma"]["amp"] for r in rs])
            det = sum(r["gray"]["zc"] > thr for r in rs)
            # injected luma-ish contrast at the centre pixel: gray adds amp to all; red adds 3*amp to R only
            inj_g = a if c == "gray" else a  # mean over BGR of the centre pixel = amp in both cases
            inj_c = 0.0 if c == "gray" else 3 * a
            print(f"   {c:4s} {a:4.0f} DN: z {zg:5.1f} (margin {zg-thr:+5.1f}, detected {det}/{len(rs)}), "
                  f"luma kept {ag:5.2f}/{inj_g:.0f} = {100*ag/inj_g:3.0f}%"
                  + (f", red-chroma kept {ac:5.2f}/{inj_c:.0f} = {100*ac/inj_c:3.0f}%" if inj_c else ""))
            rows.append((name, mbps, c, a, zg, zg - thr, det, ag / inj_g, (ac / inj_c) if inj_c else np.nan))
np.save(work / "encoder_sweep.npy", np.array(rows, dtype=object), allow_pickle=True)
