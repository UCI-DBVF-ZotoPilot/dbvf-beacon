"""Streaming GPU beacon detector: one pass over the video, memory independent of length.

Why streaming: the square-wave matched filter only needs, per pixel, running sums
(correlations with cos/sin at the blink frequency and its odd harmonics, with the
nuisance regressors, the sum of squares, and a Welch noise spectrum). These accumulate
frame by frame, so a 60 s clip costs the same GPU memory as a 7.5 s one and no
stabilized stack is ever stored. This is per-pixel lock-in (quadrature) detection on
registered video, the camera analogue of a lock-in amplifier / track-before-detect.

Passes
  0. probe     container timestamps (no decode) -> frame times, dropped frames
  1. register  ORB on CPU threads (half-res), descriptor matching on the GPU (Hamming via
               one matmul), USAC-MAGSAC homography (OpenCV), frame -> reference (middle).
  2. stream    threaded decode of the Y plane -> pinned -> GPU chunks; per chunk:
               homography warp + residual dense flow (OpenCV DIS medium, half res, CPU
               worker threads overlapped with the GPU; a GPU tile-LK option exists but
               was not accurate enough near high-contrast edges), normalized-convolution
               spatial high-pass, point-spread
               blur, then accumulate  Q^T x, H^T x, sum x^2, 2x2-binned Welch PSD, mean.
  3. score     per pixel and blink rate: OLS z, whitened GLS z (line-excluding PSD),
               square-wave shape test, max over 50 phases and the frequency offsets,
               decoy-calibrated false-alarm rate (FA per Mpx.s, Pfa per frame).
  4. probe     (optional) full time series at the top candidates only, for folding,
               per-cycle consistency and harmonic checks.

usage: stream_detect.py CLIP OUT [--rates 1.0,12.3] [--start S] [--dur S] [--gop 100]
                        [--frange 0.005] [--top 25] [--probe 8]
"""
from __future__ import annotations

import argparse
import concurrent.futures as cf
import json
import math
import os
import sys
import threading
import queue
import time
from pathlib import Path

import av
import cv2
import numpy as np
import torch
import torch.nn.functional as Fn

sys.path.insert(0, str(Path(__file__).resolve().parent))
import core  # noqa: E402  (also applies the GPU memory cap)

DEV = core.DEV
torch.backends.cuda.matmul.allow_tf32 = True
torch.backends.cudnn.allow_tf32 = True
HARM = (1, 3, 5, 7)


def log(*a):
    print(f"[{time.strftime('%H:%M:%S')}]", *a, flush=True)


# =============================================================================== 0. probe
def probe(path):
    c = av.open(str(path))
    s = c.streams.video[0]
    pts = sorted(p.pts for p in c.demux(s) if p.pts is not None)
    tb = float(s.time_base)
    W, H = s.codec_context.width, s.codec_context.height
    c.close()
    t = np.array(pts, dtype=np.float64) * tb
    return t - t[0], W, H


def frames(path, i0, i1, scale=1.0, fmt="gray"):
    """Yield (index, gray uint8 HxW) for frames i0..i1-1 (decode order == pts order;
    ProtoCam streams have no B-frames, checked by monotonic pts)."""
    c = av.open(str(path))
    s = c.streams.video[0]
    s.thread_type = "AUTO"
    last = -1
    for i, fr in enumerate(c.decode(s)):
        if fr.pts is not None and fr.pts < last:
            raise RuntimeError("non-monotonic pts (B-frames?): decode order != presentation order")
        last = fr.pts if fr.pts is not None else last
        if i < i0:
            continue
        if i >= i1:
            break
        g = fr.to_ndarray(format=fmt)
        if scale != 1.0:
            g = cv2.resize(g, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
        yield i, g
    c.close()


def prefetch(gen, depth=4):
    """Run a generator in a background thread (decode overlaps GPU work)."""
    q = queue.Queue(depth)
    END = object()

    def run():
        try:
            for item in gen:
                q.put(item)
        finally:
            q.put(END)
    threading.Thread(target=run, daemon=True).start()
    while True:
        item = q.get()
        if item is END:
            return
        yield item


# =============================================================================== 1. register
def register(path, i0, i1, nfeat=6000, scale=0.5, workers=6, thresh=2.0, method=cv2.RANSAC):
    orb_local = threading.local()

    def orb():
        if not hasattr(orb_local, "o"):
            orb_local.o = cv2.ORB_create(nfeat, fastThreshold=10)
        return orb_local.o

    def feats(item):
        i, g = item
        k, d = orb().detectAndCompute(g, None)
        pts = np.float32([p.pt for p in k]) if k else np.zeros((0, 2), np.float32)
        return i, pts, d

    F = i1 - i0
    ref_i = i0 + F // 2
    allf = {}
    ref_full = None
    rowmax = None
    with cf.ThreadPoolExecutor(workers) as ex:
        futs = []
        for i, g in prefetch(frames(path, i0, i1)):
            if i == ref_i:
                ref_full = g.copy()
            if (i - i0) % 25 == 0:      # letterbox detection: rows that are always dark
                rm = g.max(1)
                rowmax = rm if rowmax is None else np.maximum(rowmax, rm)
            small = cv2.resize(g, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
            futs.append(ex.submit(feats, (i, small)))
        for f in futs:
            i, pts, d = f.result()
            allf[i] = (pts, d)

    def bits(d):
        b = np.unpackbits(d, axis=1).astype(np.float32) * 2 - 1
        return torch.from_numpy(b).to(DEV, torch.float16)

    rp, rd = allf[ref_i]
    R = bits(rd)
    S = np.diag([scale, scale, 1.0])
    Sinv = np.linalg.inv(S)

    def match(i):
        p, d = allf[i]
        if d is None or len(d) < 8:
            return None
        D = bits(d)
        ham = (256 - D @ R.T) * 0.5
        a = ham.argmin(1)
        b = ham.argmin(0)
        idx = torch.arange(len(a), device=DEV)
        ok = (b[a] == idx) & (ham[idx, a] < 64)
        qi = idx[ok].cpu().numpy()
        ti = a[ok].cpu().numpy()
        return p[qi], rp[ti]

    pairs = {i: match(i) for i in range(i0, i1)}

    def ransac(i):
        pr = pairs[i]
        if pr is None or len(pr[0]) < 12:
            return i, None, 0
        Hm, m = cv2.findHomography(pr[0], pr[1], method, thresh, maxIters=5000, confidence=0.999)
        if Hm is None:
            return i, None, 0
        return i, Sinv @ Hm @ S, int(m.sum())

    Hs = np.zeros((F, 3, 3))
    inl = np.zeros(F, int)
    with cf.ThreadPoolExecutor(workers) as ex:
        for i, Hm, n in ex.map(ransac, range(i0, i1)):
            Hs[i - i0] = Hm if Hm is not None else np.nan
            inl[i - i0] = n
    bad = (inl < 30) | np.isnan(Hs).any((1, 2))
    for k in range(F):                       # fall back to the nearest good homography
        if bad[k]:
            good = np.nonzero(~bad)[0]
            Hs[k] = Hs[good[np.argmin(np.abs(good - k))]]
    dark_rows = rowmax < 24 if rowmax is not None else None
    return Hs, inl, bad, ref_full, ref_i - i0, dark_rows


# =============================================================================== helpers
def hp(x, m, sigma):
    """normalized-convolution high-pass of (n,1,H,W) with validity mask m (n,1,H,W)."""
    return (x - core.blur(x * m, sigma) / core.blur(m, sigma).clamp_min(1e-3)) * m


def homography_grid(Hinv, H, W, dev, scale=1.0, flow=None):
    """raw sample positions for every reference pixel: (n,H,W) sx, sy at `scale` of the
    full-res frame; flow (n,2,H,W) residual in reference px (same scale)."""
    ys, xs = torch.meshgrid(torch.arange(H, device=dev, dtype=torch.float32),
                            torch.arange(W, device=dev, dtype=torch.float32), indexing="ij")
    px = xs[None] / scale
    py = ys[None] / scale
    if flow is not None:
        px = px + flow[:, 0] / scale
        py = py + flow[:, 1] / scale
    h = Hinv.view(-1, 3, 3, 1, 1)
    den = h[:, 2, 0] * px + h[:, 2, 1] * py + h[:, 2, 2]
    sx = (h[:, 0, 0] * px + h[:, 0, 1] * py + h[:, 0, 2]) / den * scale
    sy = (h[:, 1, 0] * px + h[:, 1, 1] * py + h[:, 1, 2]) / den * scale
    return sx, sy


def sample(img, sx, sy):
    n, _, H, W = img.shape
    grid = torch.stack([2 * sx / (W - 1) - 1, 2 * sy / (H - 1) - 1], -1)
    return Fn.grid_sample(img, grid, mode="bilinear", padding_mode="zeros", align_corners=True)


def freq_grid(rate, T, frange, max_off=21):
    step = min(0.25 / (T * rate), 0.01)
    n = int(math.ceil(frange / step))
    n = min(n, max_off // 2)
    if n == 0:
        return np.array([0.0])
    return np.linspace(-frange, frange, 2 * n + 1) if frange > 0 else np.array([0.0])


def square_coeffs(phases):
    """cos/sin coefficients of a 50%-duty square wave (ON from t = phase/f) for HARM,
    shape (len(phases), 2*len(HARM)): [a1, b1, a3, b3, ...] for cos, sin."""
    C = []
    for ph in phases:
        row = []
        for n in HARM:
            amp = 2 / (math.pi * n)
            row += [-amp * math.sin(2 * math.pi * n * ph), amp * math.cos(2 * math.pi * n * ph)]
        C.append(row)
    return np.array(C)


def alias(f, fs):
    return abs(((f + fs / 2) % fs) - fs / 2)


# =============================================================================== 2+3. stream & score
def run(path, out, rates=(1.0, 12.3), start=0.0, dur=None, gop=100, frange=0.005, sigma_hp=4.0,
        psf=0.0, chunk=32, top=25, nprobe=8, phases=50, minvalid=0.5, hs_file=None, lk=True, flow_method="dis"):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    T0 = time.time()
    t_all, Wd, Hd = probe(path)
    fs = (len(t_all) - 1) / (t_all[-1] - t_all[0])
    i0 = int(np.searchsorted(t_all, start))
    i1 = len(t_all) if dur is None else int(np.searchsorted(t_all, start + dur))
    tt = t_all[i0:i1] - t_all[i0]
    F = i1 - i0
    dt = np.diff(t_all)
    drops = [(int(k), round(float(v) * 1000, 1)) for k, v in enumerate(dt) if v > 1.5 / fs]
    log(f"{Path(path).name}: {Wd}x{Hd}, {len(t_all)} frames, {fs:.3f} fps; window frames {i0}-{i1} "
        f"({tt[-1]:.2f} s); dropped-frame gaps: {drops}")

    # ---------------- pass 1
    Hs, inl, bad, ref_full, ref_k, dark_rows = register(path, i0, i1)
    if hs_file:                       # external homographies (e.g. the old pipeline's), same frames
        Hs = np.load(hs_file)[i0:i1]
        log(f"using external homographies from {hs_file}")
    log(f"registered in {time.time()-T0:.1f}s; inliers median {np.median(inl):.0f} min {inl.min()}; "
        f"fallback frames {int(bad.sum())}; letterbox rows {int(dark_rows.sum()) if dark_rows is not None else 0}")
    H, W = Hd, Wd
    P = H * W
    c0 = np.array([W / 2, H / 2, 1.0])
    mc = np.array([(h @ c0)[:2] / (h @ c0)[2] for h in Hs])

    # ---------------- design
    extra = np.column_stack([mc - mc.mean(0), np.gradient(mc, tt, axis=0)])
    Q = core.nuisance_basis(tt, gop, extra=extra)                     # (F,p) float64 on GPU
    p = Q.shape[1]
    blocks = []      # (rate, group index, group freq, offset, freq)
    for r in rates:
        offs = freq_grid(r, tt[-1], frange)
        for gi, g in enumerate([r, *core.decoys_for(r)]):
            for o in offs:
                blocks.append((r, gi, g, o, g * (1 + o)))
    nb = len(blocks)
    cols = []
    for (_, _, _, _, f) in blocks:
        for n in HARM:
            cols += [np.cos(2 * np.pi * n * f * tt), np.sin(2 * np.pi * n * f * tt)]
    Hm = torch.as_tensor(np.column_stack(cols), device=DEV, dtype=torch.float64)    # (F,K)
    K = Hm.shape[1]
    B = (Q.T @ Hm)                                                    # (p,K)
    Hp = Hm - Q @ B
    G = torch.stack([(Hp[:, 2 * j:2 * j + 2].T @ Hp[:, 2 * j:2 * j + 2]) for j in range(K // 2)])  # (K/2,2,2)
    Qf, Hf, Bf = Q.float(), Hm.float(), B.float()
    log(f"design: {p} nuisance, {nb} frequency blocks x {len(HARM)} harmonics = {K} accumulators "
        f"({K * P * 4 / 1e9:.2f} GB)")

    # ---------------- reference for LK (half res)
    ref = torch.from_numpy(ref_full.astype(np.float32)).to(DEV)[None, None]
    raw_mask = torch.ones((1, 1, H, W), device=DEV)
    if dark_rows is not None and dark_rows.any():
        raw_mask[:, :, torch.as_tensor(dark_rows, device=DEV)] = 0
    refm = raw_mask
    ref_h = Fn.avg_pool2d(ref * refm, 2)
    refm_h = (Fn.avg_pool2d(refm, 2) > 0.99).float()
    Rh = hp(ref_h, refm_h, sigma_hp / 2)
    gx = torch.zeros_like(Rh)
    gy = torch.zeros_like(Rh)
    gx[..., 1:-1] = 0.5 * (Rh[..., 2:] - Rh[..., :-2])
    gy[..., 1:-1, :] = 0.5 * (Rh[..., 2:, :] - Rh[..., :-2, :])
    TS, ST = 16, 8                                     # tile 16 / stride 8 at half res (32/16 full res)
    pool = lambda a: Fn.avg_pool2d(a, TS, ST)          # noqa: E731
    gxx, gxy, gyy = pool(gx * gx), pool(gx * gy), pool(gy * gy)
    det = gxx * gyy - gxy ** 2
    reg = 0.05 * (gxx + gyy) ** 2 / 4 + 1e-4
    Ht_, Wt_ = gxx.shape[-2:]

    # ---------------- accumulators
    acc_q = torch.zeros((p, P), device=DEV)
    acc_h = torch.zeros((K, P), device=DEV)
    acc_ss = torch.zeros(P, device=DEV)
    acc_mean = torch.zeros(P, device=DEV)
    acc_cnt = torch.zeros(P, device=DEV)
    Hb, Wb = H // 2, W // 2
    Pb = Hb * Wb
    L = 512 if F >= 1024 else max(128, 2 ** int(math.log2(max(F // 2, 128))))
    hop = L // 2
    ring = torch.zeros((L, Pb), device=DEV, dtype=torch.float16)
    win = torch.hann_window(L, periodic=False, device=DEV)
    wnorm = float((win ** 2).sum())
    psd = torch.zeros((L // 2 + 1, Pb), device=DEV)
    nseg = 0
    FD = 8                                              # stored flow: 1/8 res, full-res px
    flows = np.zeros((F, 2, H // FD, W // FD), np.float16)
    Hinv_all = torch.as_tensor(np.linalg.inv(Hs), dtype=torch.float32, device=DEV)
    prev_flow = torch.zeros((1, 2, Ht_, Wt_), device=DEV)

    def lk_flow(raw, Hinv):
        """tile LK residual (n,2,Ht,Wt) in half-res px, 2 iterations, warm-started."""
        n = raw.shape[0]
        if not lk:
            return torch.zeros((n, 2, Ht_, Wt_), device=DEV)
        rawh = Fn.avg_pool2d(raw * raw_mask, 2)
        mh = (Fn.avg_pool2d(raw_mask.expand(n, -1, -1, -1), 2) > 0.99).float()
        d = prev_flow.expand(n, -1, -1, -1).clone()
        for _ in range(2):
            fl = Fn.interpolate(d, size=(Hb, Wb), mode="bilinear", align_corners=False)
            sx, sy = homography_grid(Hinv, Hb, Wb, DEV, 0.5, fl)
            Iw = sample(rawh, sx, sy)
            m = sample(mh, sx, sy) > 0.99
            m = m.float() * refm_h
            e = (hp(Iw, m, sigma_hp / 2) - Rh) * m
            bx, by = pool(gx * e), pool(gy * e)
            wgt = pool(m)
            ddx = -(gyy * bx - gxy * by) / (det + reg)
            ddy = -(-gxy * bx + gxx * by) / (det + reg)
            upd = torch.cat([ddx, ddy], 1) * (wgt > 0.8)
            upd = Fn.avg_pool2d(Fn.pad(upd, (1, 1, 1, 1), mode="replicate"), 3, 1)
            d = (d + upd).clamp(-4, 4)
        return d

    pos = 0
    tstream = time.time()
    batch = []

    def process(batch):
        nonlocal pos, nseg, prev_flow
        n = len(batch)
        raw = torch.from_numpy(np.stack([b[0] for b in batch])).pin_memory().to(DEV, non_blocking=True).float()[:, None]
        Hinv = Hinv_all[pos:pos + n]
        if flow_method == "dis":
            fh = torch.from_numpy(np.stack([b[1] for b in batch])).to(DEV).float().permute(0, 3, 1, 2)  # half-res, full px
            fl = Fn.interpolate(fh, size=(H, W), mode="bilinear", align_corners=False)
        else:
            d = lk_flow(raw, Hinv)                                    # half-res px
            prev_flow = d[-1:].detach()
            fl = Fn.interpolate(d * 2, size=(H, W), mode="bilinear", align_corners=False)
        flows[pos:pos + n] = Fn.avg_pool2d(fl, FD).cpu().numpy().astype(np.float16)
        sx, sy = homography_grid(Hinv, H, W, DEV, 1.0, fl)
        Iw = sample(raw * raw_mask, sx, sy)
        m = (sample(raw_mask.expand(n, -1, -1, -1), sx, sy) > 0.99).float()
        x = hp(Iw, m, sigma_hp)
        if psf:
            x = core.blur(x, psf) * m
        X = x.view(n, P)
        acc_ss.add_((X * X).sum(0))
        acc_q.addmm_(Qf[pos:pos + n].T, X)
        acc_h.addmm_(Hf[pos:pos + n].T, X)
        acc_mean.add_((Iw * m).view(n, P).sum(0))
        acc_cnt.add_(m.view(n, P).sum(0))
        xb = Fn.avg_pool2d(x, 2).view(n, Pb).half()
        for k in range(n):                                            # Welch ring buffer
            fi = pos + k
            ring[fi % L] = xb[k]
            if fi + 1 >= L and (fi + 1 - L) % hop == 0:
                idx = (torch.arange(L, device=DEV) + (fi + 1)) % L
                for s0 in range(0, Pb, 65536):
                    seg = ring[idx, s0:s0 + 65536].float()
                    seg = (seg - seg.mean(0, keepdim=True)) * win[:, None]
                    psd[:, s0:s0 + 65536] += torch.fft.rfft(seg, dim=0).abs().pow(2) / wnorm
                nseg += 1
        pos += n
        core.throttle()

    # residual dense flow: OpenCV DIS (medium) at half resolution on CPU worker threads,
    # overlapped with decoding and the GPU work. flow(x): ref(x) ~ warped(x + flow(x)).
    Sh = np.diag([0.5, 0.5, 1.0])
    Shi = np.linalg.inv(Sh)
    ref_half = cv2.resize(ref_full, None, fx=0.5, fy=0.5, interpolation=cv2.INTER_AREA)
    dis_local = threading.local()

    def dis_flow(item):
        i, g = item
        if flow_method != "dis":
            return g, None
        if not hasattr(dis_local, "d"):
            dis_local.d = cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_MEDIUM)
        gh = cv2.resize(g, None, fx=0.5, fy=0.5, interpolation=cv2.INTER_AREA)
        wh = cv2.warpPerspective(gh, Sh @ Hs[i - i0] @ Shi, (W // 2, H // 2), flags=cv2.INTER_LINEAR)
        fl = dis_local.d.calc(ref_half, wh, None)
        fl = cv2.GaussianBlur(fl, (0, 0), 2) * 2.0              # smooth; to full-res px
        return g, fl.astype(np.float16)

    def flowed():
        with cf.ThreadPoolExecutor(6) as ex:
            buf = []
            for item in frames(path, i0, i1):
                buf.append(item)
                if len(buf) == 48:
                    yield from ex.map(dis_flow, buf)
                    buf = []
            if buf:
                yield from ex.map(dis_flow, buf)

    for item in prefetch(flowed(), depth=96):
        batch.append(item)
        if len(batch) == chunk:
            process(batch)
            batch = []
    if batch:
        process(batch)
    torch.cuda.synchronize()
    log(f"streamed {F} frames in {time.time()-tstream:.1f}s ({F/(time.time()-tstream):.0f} fps); "
        f"{nseg} Welch segments of {L}")
    del ring

    # ---------------- 3. score
    vfrac = (acc_cnt / F).view(H, W)
    # pixels in view for >= minvalid of the frames are scored (an LED may leave the frame
    # for part of a take); out-of-view samples contribute zeros, so z drops with coverage
    valid = vfrac >= minvalid
    mean_img = (acc_mean / acc_cnt.clamp_min(1)).view(H, W)
    psd /= max(nseg, 1)
    df = fs / L
    fbin = np.arange(L // 2 + 1) * df
    band = torch.as_tensor((fbin >= 0.6) & (fbin <= fs / 2 - df), device=DEV)
    var_b = psd[band].mean(0)                                       # binned broadband variance
    var_px = ((acc_ss - (acc_q ** 2).sum(0)) / F).clamp_min(1e-6)   # pixel residual variance
    ratio = var_px.view(H, W) / Fn.interpolate(var_b.view(1, 1, Hb, Wb), size=(H, W), mode="nearest")[0, 0].clamp_min(1e-6)
    # 5x5 spatial median: a compact LED must not inflate its own noise level (its power
    # is in var_px); extended structure keeps its level
    ratio = Fn.pad(ratio[None, None], (2, 2, 2, 2), mode="replicate")
    ratio = ratio.unfold(2, 5, 1).unfold(3, 5, 1).reshape(H, W, 25).median(-1).values
    resid = (acc_ss - (acc_q ** 2).sum(0)).clamp_min(1e-6)          # sum of squares after nuisance
    dof = F - p - 1
    # line-excluding noise level at each needed (alias) frequency, on the binned grid
    need = sorted({int(round(alias(n * f, fs) / df)) for (_, _, _, _, f) in blocks for n in HARM})
    vb = {}
    vfloor = 0.3 * var_b.median()
    for k in need:
        # line-excluding, robust noise level: bins 3-8 away on both sides (inside the
        # usable band), drop the 2 largest (other lines), mean of the rest; then 5x5
        # spatial mean on the binned grid and a floor (few Welch segments on short clips
        # make single-bin estimates noisy, and 1/v weighting amplifies that)
        nb_ = [k + o for o in (-8, -7, -6, -5, -4, -3, 3, 4, 5, 6, 7, 8) if 0 <= k + o < len(fbin) and bool(band[k + o])]
        if len(nb_) >= 4:
            vs = psd[nb_].sort(0).values
            v = vs[:-2].mean(0)
        else:
            v = var_b.clone()
        v = Fn.avg_pool2d(Fn.pad(v.view(1, 1, Hb, Wb), (2, 2, 2, 2), mode="replicate"), 5, 1).view(Pb)
        vb[k] = torch.maximum(v, vfloor)
    binidx = (torch.arange(H, device=DEV)[:, None] // 2 * Wb + torch.arange(W, device=DEV)[None, :] // 2).clamp_max(Pb - 1).view(P)
    phs = np.arange(phases) / phases
    Cph = torch.as_tensor(square_coeffs(phs), device=DEV, dtype=torch.float32)      # (50, 8)
    Gf = G.float()
    # q[m, h] = c_mh^T G_h c_mh per block (depends on the block's Gram)
    results = {}
    for r in rates:
        bidx = [j for j, b in enumerate(blocks) if b[0] == r]
        groups = [r, *core.decoys_for(r)]
        nG = len(groups)
        maps = {k: torch.full((nG, P), -1e9, device=DEV) for k in ("ols", "gls", "shape")}
        argm = torch.zeros((nG, P), dtype=torch.int32, device=DEV)
        for s0 in range(0, P, 131072):
            s1 = min(P, s0 + 131072)
            sl = slice(s0, s1)
            qx = acc_q[:, sl]
            vpx = var_px[sl]
            rat = ratio.view(P)[sl]
            bi = binidx[sl]
            for j in bidx:
                rr, gi, g, o, f = blocks[j]
                D = acc_h[8 * j:8 * j + 8, sl] - Bf[:, 8 * j:8 * j + 8].T @ qx           # (8,Pc)
                Gj = Gf[4 * j:4 * j + 4]                                                 # (4,2,2)
                cm = Cph.view(phases, 4, 2)
                q = torch.einsum("mhi,hij,mhj->mh", cm, Gj, cm)                          # (50,4)
                # OLS (white noise at the pixel's broadband level)
                num = Cph @ D
                qs = q.sum(1, keepdim=True)
                # residual variance after removing this template's fit (as the old OLS z)
                var_m = (resid[sl][None] - num * num / qs.clamp_min(1e-12)).clamp_min(1e-6) / dof
                z_ols = num / (qs * var_m).clamp_min(1e-12).sqrt()
                # GLS: per-harmonic noise level
                v = torch.stack([vb[int(round(alias(n * f, fs) / df))][bi] * rat for n in HARM])  # (4,Pc)
                Dw = D / v.repeat_interleave(2, 0)
                num_w = Cph @ Dw
                var_w = q @ (1.0 / v)
                z_gls = num_w / var_w.clamp_min(1e-12).sqrt()
                n1 = Cph[:, :2] @ Dw[:2]
                v1 = q[:, :1] @ (1.0 / v[:1])
                nh = Cph[:, 2:] @ Dw[2:]
                vh = q[:, 1:] @ (1.0 / v[1:])
                rh = (vh / (v1 + vh)).sqrt()
                d_shape = rh * n1 / v1.sqrt() - (1 - rh ** 2).sqrt() * nh / vh.clamp_min(1e-12).sqrt()
                z_sh = z_gls - 2 * torch.relu(d_shape - 2)
                zo, _ = z_ols.max(0)
                zg, ag = z_gls.max(0)
                zs = z_sh.gather(0, ag[None])[0]                    # shape at the best GLS phase
                better = zg > maps["gls"][gi, sl]
                argm[gi, sl] = torch.where(better, (j * phases + ag).int(), argm[gi, sl])
                maps["gls"][gi, sl] = torch.maximum(maps["gls"][gi, sl], zg)
                maps["shape"][gi, sl] = torch.where(better, zs, maps["shape"][gi, sl])
                maps["ols"][gi, sl] = torch.maximum(maps["ols"][gi, sl], zo)
        # CFAR-normalized OLS: each group's map standardized by its own robust spread
        # (median / MAD over valid pixels). Phase 1: across pixels z is ~Gaussian but
        # too wide by a frequency-dependent factor; this equalizes target and decoys.
        zo = maps["ols"]
        zn = torch.empty_like(zo)
        vv = valid.view(P)
        for gi in range(nG):
            samp = zo[gi][vv][::7]
            med = samp.median()
            mad = (samp - med).abs().median() * 1.4826
            zn[gi] = (zo[gi] - med) / mad.clamp_min(1e-6)
        maps["olsn"] = zn
        res = {}
        for k, mp in maps.items():
            z = torch.where(valid.view(1, P), mp, torch.zeros_like(mp)).view(nG, H, W)
            cal = calibrate(z, valid, float(tt[-1]))
            res[k] = dict(z=z, **cal)
        results[r] = dict(maps=res, argm=argm.view(nG, H, W), groups=groups)
    log(f"scored in {time.time()-T0:.1f}s total")

    # ---------------- outputs
    summary = dict(clip=str(path), window=[float(t_all[i0]), float(t_all[i1 - 1])], frames=F, fps=fs,
                   dropped_gaps=drops, inliers_median=float(np.median(inl)), fallback_frames=int(bad.sum()),
                   letterbox_rows=int(dark_rows.sum()) if dark_rows is not None else 0, rates={})
    np.save(out / "homographies.npy", Hs)
    np.save(out / "tile_flow_halfres.npy", flows)
    np.save(out / "t.npy", tt)
    np.save(out / "mean_img.npy", mean_img.cpu().numpy().astype(np.float32))
    np.save(out / "vfrac.npy", vfrac.cpu().numpy().astype(np.float16))
    cands_all = []
    for r, rd in results.items():
        rs = {}
        for k, md in rd["maps"].items():
            z = md["z"]
            np.save(out / f"z_{k}_{r:g}Hz.npy", z.cpu().numpy().astype(np.float16))
            np.save(out / f"fa_{k}_{r:g}Hz.npy", md["fa_rate"].cpu().numpy().astype(np.float32))
            pk = core.nms_peaks(z[0], top, 10, valid)
            lst = []
            for x, y, s in pk:
                j, ph_i = divmod(int(rd["argm"][0, y, x]), phases)
                lst.append(dict(x=x, y=y, score=round(s, 2), coverage=round(float(vfrac[y, x]), 3),
                                fa_per_mpxs=float(md["fa_rate"][y, x]),
                                pfa_frame=round(float(md["pfa_frame"][y, x]), 4),
                                freq=round(blocks[j][4], 5), first_on_s=round(phs[ph_i] / blocks[j][4], 4)))
            rs[k] = dict(top=lst, decoy_max=md["decoy_max"], target_max=float(z[0][valid].max()))
            if k == "olsn":
                cands_all += [(r, c) for c in lst[:nprobe]]
        summary["rates"][f"{r:g}"] = rs
        print(f"\n  rate {r:g} Hz (decoys {core.decoys_for(r)}):")
        for k in ("ols", "olsn", "gls", "shape"):
            d = rs[k]
            print(f"   {k:5s} target max {d['target_max']:7.2f}  decoy max {d['decoy_max']:7.2f}  top: " +
                  "; ".join(f"({c['x']},{c['y']}) {c['score']} FA {c['fa_per_mpxs']:.3g}" for c in d["top"][:5]))
    if nprobe and cands_all:
        summary["probe"] = probe_points(path, i0, i1, Hs, flows, tt, cands_all, H, W, raw_mask_np=raw_mask[0, 0].cpu().numpy())
    json.dump(summary, open(out / "summary.json", "w"), indent=1, default=float)
    log(f"done in {time.time()-T0:.1f}s -> {out}")
    return summary


def calibrate(z, valid, duration, nms_r=10):
    G, H, W = z.shape
    dec = []
    for g in range(1, G):
        s = torch.where(valid, z[g], torch.full_like(z[g], -1e9))
        pk = (s == Fn.max_pool2d(s[None, None], 2 * nms_r + 1, 1, nms_r)[0, 0]) & valid
        dec.append(s[pk])
    dec = torch.sort(torch.cat(dec), descending=True).values
    area = float(valid.sum()) / 1e6 * duration * (G - 1)
    cnt = torch.searchsorted(-dec, -z[0].contiguous().view(-1), right=True).view(H, W).float()
    fa = (cnt + 0.5) / area
    pfa = 1 - torch.exp(-fa * float(valid.sum()) / 1e6 * duration)
    return dict(fa_rate=fa, pfa_frame=pfa, decoy_max=float(dec[0]))


# =============================================================================== 4. probe
def probe_points(path, i0, i1, Hs, flows, tt, cands, H, W, r=16, raw_mask_np=None):
    """Re-decode once; at each candidate, warp a 33x33 patch, high-pass it locally and keep
    the centre 3x3 mean as a time series. Then fold / per-cycle / harmonic stats."""
    F = i1 - i0
    n = len(cands)
    ser = np.zeros((n, F), np.float32)
    Hinv = np.linalg.inv(Hs)
    Ht_, Wt_ = flows.shape[-2:]
    yy, xx = np.mgrid[-r:r + 1, -r:r + 1].astype(np.float32)
    for k, g in prefetch(frames(path, i0, i1)):
        fi = k - i0
        gf = g.astype(np.float32)
        for ci, (rate, c) in enumerate(cands):
            # residual flow at the candidate (tile grid at half res, stride 8 -> 16 full-res px)
            tx = min(max((c["x"] - 3.5) / 8, 0), Wt_ - 1)
            ty = min(max((c["y"] - 3.5) / 8, 0), Ht_ - 1)
            fx, fy = flows[fi, :, int(round(ty)), int(round(tx))].astype(np.float32)
            px = c["x"] + xx + fx
            py = c["y"] + yy + fy
            h = Hinv[fi]
            den = h[2, 0] * px + h[2, 1] * py + h[2, 2]
            sx = ((h[0, 0] * px + h[0, 1] * py + h[0, 2]) / den).astype(np.float32)
            sy = ((h[1, 0] * px + h[1, 1] * py + h[1, 2]) / den).astype(np.float32)
            patch = cv2.remap(gf, sx, sy, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)
            hpatch = patch - cv2.GaussianBlur(patch, (0, 0), 4)
            ser[ci, fi] = hpatch[r - 1:r + 2, r - 1:r + 2].mean()
    out = []
    for ci, (rate, c) in enumerate(cands):
        x = ser[ci] - ser[ci].mean()
        f, ph = c["freq"], c["first_on_s"] * c["freq"]
        on = ((tt * f - ph) % 1.0) < 0.5
        cyc = np.floor(tt * f - ph).astype(int)
        steps = [x[(cyc == q) & on].mean() - x[(cyc == q) & ~on].mean() for q in np.unique(cyc)
                 if ((cyc == q) & on).sum() > 1 and ((cyc == q) & ~on).sum() > 1]
        steps = np.array(steps)
        A = []
        for nh in (1, 2, 3, 4):
            A.append(abs(np.sum(x * np.exp(-2j * np.pi * nh * f * tt))) * 2 / len(x))
        fold = [float(x[((((tt * f - ph) % 1.0) * 20).astype(int)) == b].mean()) for b in range(20)]
        out.append(dict(rate=rate, x=c["x"], y=c["y"], freq=f, onoff_dn=float(np.mean(steps)) if len(steps) else 0,
                        n_cycles=int(len(steps)), frac_cycles_positive=float((steps > 0).mean()) if len(steps) else 0,
                        cycle_cv=float(steps.std() / (abs(steps.mean()) + 1e-9)) if len(steps) else 0,
                        h3_ratio=float(A[2] / (A[0] + 1e-9)), even_ratio=float((A[1] + A[3]) / (A[0] + 1e-9)),
                        fold20=[round(v, 3) for v in fold]))
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("clip")
    ap.add_argument("out")
    ap.add_argument("--rates", default="1.0,12.3")
    ap.add_argument("--start", type=float, default=0.0)
    ap.add_argument("--dur", type=float, default=None)
    ap.add_argument("--gop", type=int, default=100)
    ap.add_argument("--frange", type=float, default=0.005)
    ap.add_argument("--top", type=int, default=25)
    ap.add_argument("--probe", type=int, default=8)
    ap.add_argument("--minvalid", type=float, default=0.5, help="min fraction of frames a pixel is in view")
    ap.add_argument("--hs", default=None, help="use these homographies instead of registering")
    ap.add_argument("--no-lk", action="store_true", help="disable residual tile alignment")
    ap.add_argument("--flow", default="dis", choices=["dis", "tile"], help="residual alignment method")
    ap.add_argument("--psf", type=float, default=0.0, help="point-spread blur sigma (0 = off; 1 hurt the real LED)")
    a = ap.parse_args()
    torch.set_num_threads(4)
    run(a.clip, a.out, rates=[float(v) for v in a.rates.split(",")], start=a.start, dur=a.dur, gop=a.gop,
        frange=a.frange, top=a.top, nprobe=a.probe, minvalid=a.minvalid, hs_file=a.hs, lk=not a.no_lk, psf=a.psf, flow_method=a.flow)
