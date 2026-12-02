"""Phase 1: diagnose the false positives of the whole-frame (blind) matched-filter run.

1. Re-run the OLS matched filter (as gpu_detect.py) on one channel at the target and
   decoy frequencies. Take the top-N local maxima of raw z at ANY frequency and, for
   each, record location, category, winning frequency, harmonic structure (|A3|/|A1|,
   even harmonics, 3rd-harmonic phase), cycle-to-cycle consistency, spatial extent,
   and how much of the residual is explained by local misregistration / camera motion.
2. Calibration: pooled decoy z vs the white-noise null of the same statistic; per-pixel
   residual spectra by category; the z inflation predicted from the spectrum.

The real LED at (562, 320) is NOT used for anything here except being listed if it
shows up in the top N (it is labelled, never used to pick a threshold).

usage: diagnose_fp.py WORK [--channel R|luma] [--top 50] [--reuse]
Outputs: WORK/diag/*.json|npz|png
"""
import argparse
import json
import time
from pathlib import Path

import cv2
import numpy as np
import torch

import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pipeline"))
import core  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("work")
ap.add_argument("--channel", default="R", choices=["R", "luma"])
ap.add_argument("--top", type=int, default=50)
ap.add_argument("--reuse", action="store_true")
args = ap.parse_args()
work = Path(args.work)
out = work / "diag"
out.mkdir(exist_ok=True)
t0 = time.time()
clip = core.load_clip(work)
F, H, W = clip.shape
tt = clip.tt
fps = clip.fps

# ------------------------------------------------------------------ stabilized stack (cached)
sp = work / "core"
sp.mkdir(exist_ok=True)
if args.reuse and (sp / "stack3.npy").exists():
    stack = torch.from_numpy(np.load(sp / "stack3.npy")).to(core.DEV)
    vfrac = torch.from_numpy(np.load(sp / "vfrac.npy")).to(core.DEV)
    mean_img = np.load(sp / "mean_img.npy")
else:
    stack, vfrac, mimg = core.stabilize(clip, keep_lowpass=True)
    mean_img = mimg.cpu().numpy()
    np.save(sp / "stack3.npy", stack.cpu().numpy())
    np.save(sp / "vfrac.npy", vfrac.cpu().numpy())
    np.save(sp / "mean_img.npy", mean_img)
print(f"stack ready {tuple(stack.shape)} in {time.time()-t0:.0f}s")
valid = vfrac >= 0.9

# ------------------------------------------------------------------ categories (from the mean image)
B, G, R = mean_img
gray = 0.114 * B + 0.587 * G + 0.299 * R
gs = cv2.GaussianBlur(gray.astype(np.float32), (0, 0), 1.5)
gmag = np.hypot(cv2.Sobel(gs, cv2.CV_32F, 1, 0, ksize=3), cv2.Sobel(gs, cv2.CV_32F, 0, 1, ksize=3)) / 8
vf = vfrac.cpu().numpy()
sky = (B > 130) & (B > R + 8) & (B >= G)
sky = cv2.morphologyEx(sky.astype(np.uint8), cv2.MORPH_OPEN, np.ones((5, 5), np.uint8)).astype(bool)
sky_edge = cv2.dilate(sky.astype(np.uint8), np.ones((13, 13), np.uint8)).astype(bool) & ~cv2.erode(
    sky.astype(np.uint8), np.ones((13, 13), np.uint8)).astype(bool)
border = cv2.erode((vf >= 0.999).astype(np.uint8), np.ones((31, 31), np.uint8)) == 0
edge_thr = float(np.percentile(gmag[vf >= 0.9], 95))
edge = gmag > edge_thr
greenish = (G > R + 3) & (G > B + 3)
yy, xx = np.mgrid[0:H, 0:W]
left = xx < 410          # trees / building / sky side of this clip (hand-set from the reference frame)
CATS = ["frame-border", "sky-boundary", "high-contrast-edge", "foliage", "textured-grass", "other"]
cat = np.full((H, W), 5, np.int8)
cat[(~left) & greenish] = 4
cat[left & ~sky] = 3
cat[edge] = 2
cat[sky_edge] = 1
cat[border] = 0
np.save(out / "category.npy", cat)
pal = np.array([[128, 128, 128], [255, 200, 0], [0, 0, 255], [0, 140, 0], [120, 255, 120], [200, 0, 200]], np.uint8)
viz = (0.5 * np.clip(mean_img.transpose(1, 2, 0), 0, 255) + 0.5 * pal[cat]).astype(np.uint8)
cv2.imwrite(str(out / "category_map.png"), viz)

# ------------------------------------------------------------------ matched filter, all groups
w = core.W_R if args.channel == "R" else core.W_LUMA
X = core.channel_mix(stack, w)                      # (F, P) float32
Q = core.nuisance_basis(tt)
groups = [1.0, *core.DECOYS]
S, Sn, meta = core.template_bank(tt, groups, Q)
zmax, zarg = core.matched_filter(X, Q, Sn, len(groups))
NT = Sn.shape[1] // len(groups)
zall, gwin = zmax.max(0)
zall = torch.where(valid.view(-1), zall, torch.zeros_like(zall)).view(H, W)
peaks = core.nms_peaks(zall, args.top, radius=10, valid=valid)
print(f"matched filter + peaks in {time.time()-t0:.0f}s; dof {F - Q.shape[1] - 1}")

Qn = Q.cpu().numpy()
proj = lambda a: a - Qn @ (Qn.T @ a)  # noqa: E731
dof = F - Qn.shape[1] - 1
mc = np.load(work / "motion.npy")
vel = np.gradient(mc, tt, axis=0)
motion_reg = proj(np.column_stack([mc - mc.mean(0), vel]))


def harmonics(x, f, nmax=5):
    """complex amplitudes A_n of n*f (least squares, nuisance-projected regressors)."""
    cols = []
    for n in range(1, nmax + 1):
        cols += [np.cos(2 * np.pi * n * f * tt), np.sin(2 * np.pi * n * f * tt)]
    M = proj(np.column_stack(cols))
    beta, *_ = np.linalg.lstsq(M, x, rcond=None)
    res = x - M @ beta
    s2 = res @ res / (F - Qn.shape[1] - M.shape[1])
    cov = s2 * np.linalg.inv(M.T @ M)
    A = beta[0::2] - 1j * beta[1::2]   # x ~ Re(A e^{i 2 pi n f t})
    sA = np.sqrt(np.diag(cov)[0::2] + np.diag(cov)[1::2])
    return A, sA


def cycle_stats(x, f, ph):
    cyc = np.floor(tt * f - ph).astype(int)
    on = ((tt * f - ph) % 1.0) < 0.5
    d, c = [], []
    for q in range(cyc.min(), cyc.max() + 1):
        mk = cyc == q
        if mk.sum() < 0.95 * fps / f:
            continue
        d.append(x[mk & on].mean() - x[mk & ~on].mean())
        c.append(np.sum(x[mk] * np.exp(-2j * np.pi * f * tt[mk])))
    d, c = np.array(d), np.array(c)
    return dict(n_cycles=len(d), onoff=d.round(2).tolist(),
                frac_positive=float((d > 0).mean()) if len(d) else np.nan,
                cv=float(d.std() / abs(d.mean())) if len(d) else np.nan,
                phase_coherence=float(abs(c.sum()) / np.abs(c).sum()) if len(c) else np.nan)


def local_shift(xc, yc, r=20, core_r=3):
    """Lucas-Kanade shift of the stabilized luma patch vs its temporal mean, per frame,
    excluding the central (2*core_r+1)^2 so a blinking point does not drive it."""
    y0, y1, x0, x1 = max(0, yc - r), min(H, yc + r + 1), max(0, xc - r), min(W, xc + r + 1)
    pt = (stack[:, :, y0:y1, x0:x1].float() * torch.tensor(core.W_LUMA, device=core.DEV).view(1, 3, 1, 1)).sum(1)
    pt = pt.cpu().numpy()
    mu = pt.mean(0)
    gy, gx = np.gradient(mu)
    m = np.ones_like(mu, bool)
    m[max(0, yc - core_r - y0):yc + core_r + 1 - y0, max(0, xc - core_r - x0):xc + core_r + 1 - x0] = False
    A = np.column_stack([gx[m], gy[m]])
    d = -np.linalg.lstsq(A, (pt - mu)[:, m].T, rcond=None)[0].T   # (F,2): I_t ~ mu - grad.d
    return d, gx[yc - y0, xc - x0], gy[yc - y0, xc - x0]


def r2(x, M):
    beta, *_ = np.linalg.lstsq(M, x, rcond=None)
    return float(1 - ((x - M @ beta) ** 2).sum() / (x ** 2).sum())


# ------------------------------------------------------------------ per-peak record
St = S.cpu().numpy()
rows = []
for rank, (x, y, z) in enumerate(peaks):
    pi = y * W + x
    g = int(gwin[pi])
    ti = g * NT + int(zarg[g, pi])
    _, f, ph = meta[ti]
    xs = proj(X[:, pi].cpu().numpy().astype(np.float64))
    A, sA = harmonics(xs, f)
    a1 = abs(A[0])
    h3 = abs(A[2]) / a1
    even = (abs(A[1]) + abs(A[3])) / a1
    ph3 = float(np.cos(np.angle(A[2]) - 3 * np.angle(A[0]) - np.pi))   # +1 for a square wave
    cs = cycle_stats(xs, f, ph)
    # spatial extent: on-off amplitude map of the winning template in a 31x31 window
    s = St[:, ti]
    ys0, ys1, xs0, xs1 = max(0, y - 15), min(H, y + 16), max(0, x - 15), min(W, x + 16)
    win = X.view(F, H, W)[:, ys0:ys1, xs0:xs1].cpu().numpy().reshape(F, -1).astype(np.float64)
    amap = (s @ (win - Qn @ (Qn.T @ win)) / (s @ s)).reshape(ys1 - ys0, xs1 - xs0)
    apk = amap[y - ys0, x - xs0]
    lab_n, lab = cv2.connectedComponents((amap > 0.5 * apk).astype(np.uint8), connectivity=8)
    area = int((lab == lab[y - ys0, x - xs0]).sum())
    rr = np.hypot(*np.mgrid[ys0 - y:ys1 - y, xs0 - x:xs1 - x])
    compact = float(apk / (np.abs(amap[(rr >= 6) & (rr <= 15)]).mean() + 1e-9))
    d, gxp, gyp = local_shift(x, y)
    dproj = proj(d)
    rows.append(dict(
        rank=rank, x=x, y=y, z=round(z, 2), category=CATS[cat[y, x]],
        group=g, freq=round(float(f), 4), is_target=g == 0, first_on=round(float(ph / f), 3),
        z_target=round(float(zmax[0, pi]), 2), z_bestdecoy=round(float(zmax[1:, pi].max()), 2),
        onoff_dn=round(float(apk), 2), A1=round(a1, 3), A1_snr=round(a1 / sA[0], 1),
        h3_ratio=round(float(h3), 3), even_ratio=round(float(even), 3), h3_phase_cos=round(ph3, 2),
        A3_snr=round(abs(A[2]) / sA[2], 1), **cs, area_halfmax=area, compactness=round(compact, 1),
        grad_mag=round(float(gmag[y, x]), 2), shift_rms_px=round(float(np.sqrt((dproj ** 2).sum(1).mean())), 3),
        r2_local_shift=round(r2(xs, dproj), 3), r2_camera_motion=round(r2(xs, motion_reg), 3),
        real_led=bool(np.hypot(x - 562, y - 320) < 12)))
    print(f"#{rank:2d} ({x:4d},{y:3d}) z={z:5.1f} {CATS[cat[y,x]]:18s} f={f:.3f}{'*' if g==0 else ' '} "
          f"h3={h3:.2f} ev={even:.2f} ph3={ph3:+.2f} coh={cs['phase_coherence']:.2f} "
          f"pos={cs['frac_positive']:.2f} area={area:3d} cmp={compact:4.1f} "
          f"R2shift={rows[-1]['r2_local_shift']:.2f} R2cam={rows[-1]['r2_camera_motion']:.2f}"
          f"{'  <- real LED' if rows[-1]['real_led'] else ''}")
json.dump(rows, open(out / f"top{args.top}_{args.channel}.json", "w"), indent=1)

# montage of the top peaks (mean image crops, 41x41, x4)
tiles = []
for r in rows:
    x, y = r["x"], r["y"]
    crop = np.zeros((41, 41, 3), np.uint8)
    y0, x0 = y - 20, x - 20
    src = np.clip(mean_img.transpose(1, 2, 0), 0, 255).astype(np.uint8)
    sy0, sy1, sx0, sx1 = max(0, y0), min(H, y0 + 41), max(0, x0), min(W, x0 + 41)
    crop[sy0 - y0:sy1 - y0, sx0 - x0:sx1 - x0] = src[sy0:sy1, sx0:sx1]
    crop = cv2.resize(crop, (123, 123), interpolation=cv2.INTER_NEAREST)
    cv2.drawMarker(crop, (61, 61), (0, 0, 255), cv2.MARKER_CROSS, 10, 1)
    cv2.putText(crop, f"{r['rank']} {r['category'][:6]}", (2, 12), cv2.FONT_HERSHEY_SIMPLEX, 0.38, (255, 255, 255), 1)
    tiles.append(crop)
while len(tiles) % 10:
    tiles.append(np.zeros_like(tiles[0]))
cv2.imwrite(str(out / f"top{args.top}_{args.channel}_montage.png"),
            np.vstack([np.hstack(tiles[i:i + 10]) for i in range(0, len(tiles), 10)]))

# ------------------------------------------------------------------ calibration
summary = {}
# (a) white-noise null of the same max-over-templates statistic
torch.manual_seed(0)
Xn = torch.randn((F, 200_000), device=core.DEV)
zn, _ = core.matched_filter(Xn, Q, Sn, len(groups))
zn_dec = zn[1:].flatten().cpu().numpy()
zr_dec = zmax[1:][:, valid.view(-1)].flatten()[::5].cpu().numpy()
qs = [0.5, 0.9, 0.99, 0.999, 0.9999]
summary["null_white_decoy_q"] = {str(q): float(np.quantile(zn_dec, q)) for q in qs}
summary["real_decoy_q"] = {str(q): float(np.quantile(zr_dec, q)) for q in qs}
summary["real_decoy_max"] = float(zmax[1:][:, valid.view(-1)].max())
summary["null_white_max_over_1e6"] = float(zn_dec.max())
# (b) one fixed template (decoy 1.21 Hz, df 0, phase 0): z across pixels should be N(0,1)
g = 3
ti = g * NT + 3 * 50   # dfs index 3 = 0 offset, phase 0
s = Sn[:, ti:ti + 1].float()
Xo = X[:, ::3] - Q.float() @ (Q.float().T @ X[:, ::3])
C = (s.T @ Xo)[0]
zf = C / ((Xo * Xo).sum(0) - C * C).clamp_min(1e-6).div(dof).sqrt()
zf = zf[valid.view(-1)[::3]].cpu().numpy()
summary["fixed_template_z"] = dict(std=float(zf.std()), mad_std=float(1.4826 * np.median(np.abs(zf - np.median(zf)))),
                                   frac_abs_gt4=float((abs(zf) > 4).mean()), gauss_frac_abs_gt4=6.3e-5,
                                   kurtosis=float(((zf - zf.mean()) ** 4).mean() / zf.var() ** 2))
# (c) residual spectra by category, and the predicted z inflation for a square wave at f
rng = np.random.default_rng(0)
vflat = valid.view(-1).cpu().numpy()
catf = cat.reshape(-1)
freqs = np.fft.rfftfreq(F, 1 / fps)
spec = {}
infl = {}
lag1 = {}
kurt = {}
for ci, cname in enumerate(CATS):
    idx = np.nonzero(vflat & (catf == ci))[0]
    if len(idx) < 50:
        continue
    idx = rng.choice(idx, min(4000, len(idx)), replace=False)
    xo = X[:, torch.as_tensor(idx, device=core.DEV)]
    xo = (xo - Q.float() @ (Q.float().T @ xo)).cpu().numpy().astype(np.float64)
    P = np.abs(np.fft.rfft(xo, axis=0)) ** 2
    P /= P[freqs > 0.6].mean(0, keepdims=True)          # each pixel normalized to its own broadband level
    spec[cname] = np.median(P, 1)
    Pm = P.mean(1)
    lag1[cname] = float(np.median((xo[1:] * xo[:-1]).sum(0) / (xo * xo).sum(0)))
    kurt[cname] = float(np.median((xo ** 4).mean(0) / (xo ** 2).mean(0) ** 2))
    # inflation of z^2 for a square wave: sum_n w_n S(n f) / S_mean, w_n = 8/(pi^2 n^2), odd n
    ik = {}
    for f0 in groups:
        num = 0
        for n in (1, 3, 5, 7):
            k = np.abs(freqs - n * f0) < 0.15
            num += 8 / (np.pi ** 2 * n ** 2) * Pm[k].mean()
        ik[str(f0)] = float(num / (8 / np.pi ** 2 * sum(1 / n ** 2 for n in (1, 3, 5, 7))))
    infl[cname] = ik
summary["lag1_autocorr_median"] = lag1
summary["kurtosis_median"] = kurt
summary["z2_inflation_by_freq"] = infl
np.savez(out / f"spectra_{args.channel}.npz", freqs=freqs, **spec)
json.dump(summary, open(out / f"calibration_{args.channel}.json", "w"), indent=1)
print(json.dumps(summary, indent=1))

import matplotlib  # noqa: E402
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
fig, ax = plt.subplots(1, 2, figsize=(13, 4.5))
for k, v in spec.items():
    sm = np.convolve(v, np.ones(5) / 5, "same")
    ax[0].loglog(freqs[1:], sm[1:], label=k)
for f0 in groups:
    ax[0].axvline(f0, color="k" if f0 == 1 else "0.7", lw=0.6, ls=":")
ax[0].set_xlabel("Hz")
ax[0].set_ylabel("median residual PSD / own broadband (>0.6 Hz) mean")
ax[0].legend(fontsize=8)
ax[0].set_title(f"residual spectra by category ({args.channel})")
bins = np.linspace(0, 40, 161)
ax[1].hist(zn_dec, bins, density=True, histtype="step", label="white-noise null (decoy groups)")
ax[1].hist(zr_dec, bins, density=True, histtype="step", label="real clip, decoy groups")
ax[1].set_yscale("log")
ax[1].legend()
ax[1].set_xlabel("max-over-templates z")
fig.tight_layout()
fig.savefig(out / f"calibration_{args.channel}.png", dpi=90)
print(f"done in {time.time()-t0:.0f}s")
