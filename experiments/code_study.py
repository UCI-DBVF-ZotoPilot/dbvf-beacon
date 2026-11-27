"""Far-range waveform study on REAL footage: square 1 Hz, square 12.3 Hz, m-sequence 63,
Manchester(m-seq 31), and an unresolved 4-LED constellation with one Gold code per LED.

Synthetic LEDs are drawn into the raw frames of a beacon-free real clip, following the
clip's measured camera motion (stream_detect outputs: homographies + residual flow), with
exposure integration and an optional rolling-shutter row delay. Arms:
  none   : injected frames go straight to the detector (no extra codec)
  x264   : injected frames are re-encoded with x264 baseline 8 Mbps, 1 s GOP (phone-like)
           before detection; also measures the codec's step transfer per waveform
All waveforms are detected with the same epoch-folding detector (pipeline/fold_detect.py)
and calibrated with the same random-code decoys, so they compare on equal terms.

usage: code_study.py CLIP STREAM_OUT [--arm none|x264] [--amps 0.5,1,2,4] [--sites 5]
"""
import argparse
import io
import json
import sys
import tempfile
import time
from pathlib import Path

import av
import cv2
import numpy as np
import torch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "pipeline")]
import codes  # noqa: E402
import core  # noqa: E402
import fold_detect as fd  # noqa: E402
import stream_detect as sd  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("clip")
ap.add_argument("sout")
ap.add_argument("--arm", default="none", choices=["none", "x264", "mjpeg-q3", "mjpeg-q8"])
ap.add_argument("--amps", default="0.5,1,2,4")
ap.add_argument("--sites", type=int, default=5)
ap.add_argument("--exp", type=float, default=0.005, help="exposure (s)")
ap.add_argument("--readout", type=float, default=0.008, help="rolling-shutter readout (s); 0 = global shutter")
ap.add_argument("--seed", type=int, default=3)
ap.add_argument("--out", default=None)
a = ap.parse_args()
torch.set_num_threads(4)
rng = np.random.default_rng(a.seed)
sout = Path(a.sout)
Hs = np.load(sout / "homographies.npy")
flows = np.load(sout / "tile_flow_halfres.npy").astype(np.float32)     # 1/8 res, full-res px
vf = np.load(sout / "vfrac.npy").astype(np.float32)
t_all, W, H = sd.probe(a.clip)
F = len(Hs)
tt = t_all[:F] - t_all[0]

# ---------------------------------------------------------------- beacons
lib = codes.library()
gold = [codes.Waveform(codes.gold(6, k), 25.0) for k in (2, 3, 4, 5)]
KINDS = ["square_1Hz", "square_12.3Hz", "mseq63_25cps", "manch_mseq31_25cps", "gold4_constellation",
         "shared4_constellation"]
amps = [float(v) for v in a.amps.split(",")]
ok = vf >= 0.99
ok[:40] = ok[-40:] = False
ok[:, :40] = ok[:, -40:] = False
cand = np.argwhere(ok)
rng.shuffle(cand)
sites = []
for y, x in cand:
    if all((x - s["x"]) ** 2 + (y - s["y"]) ** 2 >= 42 ** 2 for s in sites):
        sites.append(dict(x=int(x), y=int(y)))
    if len(sites) >= len(KINDS) * len(amps) * a.sites:
        break
assert len(sites) >= len(KINDS) * len(amps) * a.sites, f"only {len(sites)} sites fit"
k = 0
for kind in KINDS:
    for amp in amps:
        for _ in range(a.sites):
            s = sites[k]
            k += 1
            s.update(kind=kind, amp=amp)
            if kind == "shared4_constellation":     # 4 LEDs ~2 px apart, all the same code and phase
                ph = float(rng.uniform())
                s["leds"] = [(dx, dy, codes.Waveform(lib["mseq63_25cps"].chips, 25.0, phase=ph))
                             for dx, dy in [(-1, -1), (1, -1), (1, 1), (-1, 1)]]
            elif kind == "gold4_constellation":     # 4 LEDs ~2 px apart, unresolved, own code each
                s["leds"] = [(dx, dy, codes.Waveform(g.chips, 25.0, phase=float(rng.uniform())))
                             for (dx, dy), g in zip([(-1, -1), (1, -1), (1, 1), (-1, 1)], gold)]
            else:
                w = lib[kind]
                s["leds"] = [(0, 0, codes.Waveform(w.chips, w.rate, phase=float(rng.uniform())))]
print(f"{len(sites)} sites, arm {a.arm}, exposure {a.exp*1e3:.0f} ms, readout {a.readout*1e3:.0f} ms")
FD = 8
Ht_, Wt_ = flows.shape[-2:]
Hinv = np.linalg.inv(Hs)
R = 4
gy, gx = np.mgrid[-R:R + 1, -R:R + 1].astype(np.float32)


def raw_pos(i, x, y):
    tx = int(round(min(max((x - 3.5) / FD, 0), Wt_ - 1)))
    ty = int(round(min(max((y - 3.5) / FD, 0), Ht_ - 1)))
    fx, fy = flows[i, :, ty, tx]
    p = Hinv[i] @ np.array([x + fx, y + fy, 1.0])
    return p[0] / p[2], p[1] / p[2]


def inject(i, t, g):
    f = g.astype(np.float32)
    for s in sites:
        for dx, dy, w in s["leds"]:
            u, v = raw_pos(i, s["x"] + dx, s["y"] + dy)
            iu, iv = int(round(u)), int(round(v))
            if iu < R or iv < R or iu >= W - R or iv >= H - R:
                continue
            lvl = w.exposure_fraction(np.array([t + a.readout * v / H]), a.exp)[0]
            if lvl <= 0:
                continue
            f[iv - R:iv + R + 1, iu - R:iu + R + 1] += s["amp"] * lvl * np.exp(-((gx - (u - iu)) ** 2 + (gy - (v - iv)) ** 2) / (2 * 0.8 ** 2))
    return np.clip(np.rint(f), 0, 255).astype(np.uint8)


# ---------------------------------------------------------------- detector families
fams = [
    fd.Family("p1", lib["square_1Hz"].period, {"square_1Hz": lib["square_1Hz"]}, chips=20, exp=a.exp),
    fd.Family("p12.3", lib["square_12.3Hz"].period, {"square_12.3Hz": lib["square_12.3Hz"]}, chips=20, exp=a.exp, bins=16),
    fd.Family("p2.52", 63 / 25.0, {"mseq63_25cps": lib["mseq63_25cps"], "gold4_sum": gold, "gold_single": gold[0]},
              chips=63, exp=a.exp),
    fd.Family("p2.48", 62 / 25.0, {"manch_mseq31_25cps": lib["manch_mseq31_25cps"]}, chips=62, exp=a.exp),
]
TEMPLATE_OF = {"square_1Hz": ("p1", "square_1Hz"), "square_12.3Hz": ("p12.3", "square_12.3Hz"),
               "mseq63_25cps": ("p2.52", "mseq63_25cps"), "manch_mseq31_25cps": ("p2.48", "manch_mseq31_25cps"),
               "gold4_constellation": ("p2.52", "gold4_sum"), "shared4_constellation": ("p2.52", "mseq63_25cps")}

# ---------------------------------------------------------------- run
t0 = time.time()
ref = None
for i, g in sd.frames(a.clip, F // 2, F // 2 + 1):
    ref = g
src = a.clip
if a.arm != "none":
    mj = a.arm.startswith("mjpeg")
    tmp = Path(tempfile.gettempdir()) / "beacon-sim" / f"inj_{a.arm}_seed{a.seed}.{'avi' if mj else 'mp4'}"
    tmp.parent.mkdir(exist_ok=True)
    out = av.open(str(tmp), "w")
    if mj:      # intra-only, fixed quantizer (OV9281-like; the camera's real quality is unknown)
        q = a.arm.split("-q")[1]
        vs = out.add_stream("mjpeg", rate=100)
        vs.width, vs.height, vs.pix_fmt = W, H, "yuvj420p"
        vs.bit_rate = 400_000_000
        vs.options = {"qmin": q, "qmax": q, "threads": "4"}
        pf = "yuvj420p"
    else:
        vs = out.add_stream("libx264", rate=100)
        vs.width, vs.height, vs.pix_fmt = W, H, "yuv420p"
        vs.bit_rate = 8_000_000
        vs.options = {"profile": "baseline", "preset": "fast", "g": "100", "bf": "0", "threads": "4",
                      "x264-params": "keyint=100:min-keyint=100:scenecut=0:nal-hrd=cbr:vbv-maxrate=8000:vbv-bufsize=8000"}
        pf = "yuv420p"
    for i, g in sd.prefetch(sd.frames(a.clip, 0, F)):
        rgb = cv2.cvtColor(inject(i, tt[i], g), cv2.COLOR_GRAY2BGR)
        vf_ = av.VideoFrame.from_ndarray(rgb, format="bgr24").reformat(format=pf)
        vf_.pts = i
        for p in vs.encode(vf_):
            out.mux(p)
    for p in vs.encode():
        out.mux(p)
    out.close()
    print(f"encoded {tmp.name} ({tmp.stat().st_size*8/tt[-1]/1e6:.0f} Mbps) in {time.time()-t0:.0f}s")
    src, hook = str(tmp), None
else:
    hook = inject
res = fd.run(src, fams, dur=None, hs=(Hs, ref), inject=hook)
print(f"detector: stream {res['stream_s']:.0f}s, total {res['total_s']:.0f}s")

# ---------------------------------------------------------------- evaluate
valid = res["valid"]
dur = float(res["tt"][-1])
area = float(valid.sum()) / 1e6 * dur
excl = [(s["x"], s["y"], 15) for s in sites]
rows = []
cache = {}
for s in sites:
    fam, lab = TEMPLATE_OF[s["kind"]]
    z = res["maps"][fam]["true"][lab]
    v = float(z[s["y"] - 2:s["y"] + 3, s["x"] - 2:s["x"] + 3].max())
    key = (fam, lab)
    if key not in cache:
        bg = fd.nms_values(z, valid, excl)
        dec = torch.cat([fd.nms_values(d, valid, excl) for d in res["maps"][fam]["decoys"]])
        dec = torch.sort(dec, descending=True).values
        nd = len(res["maps"][fam]["decoys"])
        thr = float(dec[int(0.01 * area * nd)]) if int(0.01 * area * nd) < len(dec) else float(dec[-1])
        cache[key] = (bg, dec, nd, thr)
    bg, dec, nd, thr = cache[key]
    rank = 1 + int((bg >= v).sum())
    fa = (int((dec >= v).sum()) + 0.5) / (area * nd)
    rows.append(dict(kind=s["kind"], amp=s["amp"], x=s["x"], y=s["y"], z=v, rank=rank, fa=fa, det=v >= thr))
    if s["kind"] == "gold4_constellation":           # also score with a single Gold code
        z1 = res["maps"]["p2.52"]["true"]["gold_single"]
        rows[-1]["z_single_code"] = float(z1[s["y"] - 2:s["y"] + 3, s["x"] - 2:s["x"] + 3].max())
print(f"\nPd at a decoy-calibrated threshold of 0.01 FA/Mpx.s; median z; median whole-frame rank "
      f"(rank among all background maxima of that template's map)")
print(f"  {'waveform':22s} " + " ".join(f"{'A=' + str(a_) + ' DN':>20s}" for a_ in amps))
summary = {}
for kind in KINDS:
    cells = []
    for amp in amps:
        rr = [r for r in rows if r["kind"] == kind and r["amp"] == amp]
        pd = np.mean([r["det"] for r in rr])
        cells.append(f"Pd {pd:.1f} z {np.median([r['z'] for r in rr]):5.1f} r{int(np.median([r['rank'] for r in rr])):4d}")
        summary[f"{kind}/{amp}"] = dict(pd=float(pd), z_med=float(np.median([r["z"] for r in rr])),
                                        rank_med=float(np.median([r["rank"] for r in rr])))
    print(f"  {kind:22s} " + " ".join(f"{c:>20s}" for c in cells))
cr = [r for r in rows if r["kind"] == "gold4_constellation"]
print(f"\nconstellation: median z with the summed 4-code template {np.median([r['z'] for r in cr]):.1f} "
      f"vs a single LED's code {np.median([r['z_single_code'] for r in cr]):.1f}")
for fam in res["maps"]:
    for lab, z in res["maps"][fam]["true"].items():
        bg = fd.nms_values(z, valid, excl)
        print(f"  background max of {lab:20s}: {float(bg[0]):6.2f}   (decoy p99.9 of maxima "
              f"{float(torch.quantile(torch.cat([fd.nms_values(d, valid, excl) for d in res['maps'][fam]['decoys']]).float(), 0.999)):.2f})")
outp = Path(a.out) if a.out else Path(tempfile.gettempdir()) / "beacon-sim" / f"code_study_{a.arm}_seed{a.seed}.json"
outp.parent.mkdir(exist_ok=True)
json.dump(dict(args=vars(a), summary=summary, rows=rows), open(outp, "w"), indent=1, default=float)
print("saved", outp)
