"""Epoch-folding detector: streaming detection of ANY periodic beacon waveform (square
waves, Manchester, m-sequences, Gold codes, sums of codes from an unresolved
constellation) on registered video.

Per pixel, the high-passed brightness is added into B phase bins of each candidate
period ("folding", as in pulsar timing). After one pass, the folded profile is
correlated with the code template at every cyclic shift (FFT along the bins); the score
is the max over shifts, normalized by the pixel's own noise. Decoy templates (random
balanced codes of the same length and period) give the empirical null on the same data,
so different waveforms are compared on equal terms.

Same front end as stream_detect.py: threaded decode, ORB registration, half-res DIS
residual flow on worker threads, GPU warp + spatial high-pass, plus a temporal high-pass
(running mean, tau 2 s). An optional `inject(i, t, gray)` hook modifies each raw frame
before processing (used by experiments/code_study.py).
"""
from __future__ import annotations

import concurrent.futures as cf
import math
import sys
import threading
import time
from pathlib import Path

import cv2
import numpy as np
import torch
import torch.nn.functional as Fn

sys.path.insert(0, str(Path(__file__).resolve().parent))
import core  # noqa: E402
import stream_detect as sd  # noqa: E402

DEV = core.DEV


class Family:
    """one fold accumulator (one period) and the templates scored against it."""

    def __init__(self, name, period, templates, n_decoys=20, chips=None, seed=0, exp=0.0, bins=None, fs=100.0):
        self.name, self.period = name, float(period)
        self.B = bins or max(8, int(round(period * fs)))
        self.templates = templates                    # {label: Waveform or list of Waveforms (summed)}
        rng = np.random.default_rng(seed)
        n = chips or 63
        self.decoys = []
        for _ in range(n_decoys):
            c = np.zeros(n, np.uint8)
            c[rng.choice(n, n // 2, replace=False)] = 1
            self.decoys.append(c)
        self.exp = exp

    def template_bins(self, w):
        ws = w if isinstance(w, (list, tuple)) else [w]
        return sum(x.template(self.B, self.exp) for x in ws)

    def decoy_bins(self, c):
        k = np.floor((np.arange(self.B) + 0.5) / self.B * len(c)).astype(int)
        return c[k].astype(np.float64)


def run(path, families, start=0.0, dur=None, hs=None, inject=None, sigma_hp=4.0, tau=2.0, chunk=32, minvalid=0.5):
    T0 = time.time()
    t_all, W, H = sd.probe(path)
    fs = (len(t_all) - 1) / (t_all[-1] - t_all[0])
    i0 = int(np.searchsorted(t_all, start))
    i1 = len(t_all) if dur is None else int(np.searchsorted(t_all, start + dur))
    tt = t_all[i0:i1] - t_all[i0]
    F = i1 - i0
    if hs is None:
        Hs, inl, bad, ref_full, _, _ = sd.register(path, i0, i1)
    else:
        Hs, ref_full = hs
    P = H * W
    raw_mask = torch.ones((1, 1, H, W), device=DEV)
    acc = {f.name: torch.zeros((f.B, P), device=DEV) for f in families}
    cnt = {f.name: torch.zeros(f.B, device=DEV) for f in families}
    ss = torch.zeros(P, device=DEV)
    vcount = torch.zeros(P, device=DEV)
    ema = None
    alpha = 1.0 / (tau * fs)
    Hinv_all = torch.as_tensor(np.linalg.inv(Hs), dtype=torch.float32, device=DEV)
    Sh = np.diag([0.5, 0.5, 1.0])
    Shi = np.linalg.inv(Sh)
    ref_half = cv2.resize(ref_full, None, fx=0.5, fy=0.5, interpolation=cv2.INTER_AREA)
    loc = threading.local()

    def prep(item):
        i, g = item
        if inject is not None:
            g = inject(i - i0, tt[i - i0], g)
        if not hasattr(loc, "d"):
            loc.d = cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_MEDIUM)
        gh = cv2.resize(g, None, fx=0.5, fy=0.5, interpolation=cv2.INTER_AREA)
        wh = cv2.warpPerspective(gh, Sh @ Hs[i - i0] @ Shi, (W // 2, H // 2), flags=cv2.INTER_LINEAR)
        fl = cv2.GaussianBlur(loc.d.calc(ref_half, wh, None), (0, 0), 2) * 2.0
        return g, fl.astype(np.float16)

    def gen():
        with cf.ThreadPoolExecutor(6) as ex:
            buf = []
            for item in sd.frames(path, i0, i1):
                buf.append(item)
                if len(buf) == 48:
                    yield from ex.map(prep, buf)
                    buf = []
            if buf:
                yield from ex.map(prep, buf)

    pos = 0
    batch = []

    def process(batch):
        nonlocal pos, ema
        n = len(batch)
        raw = torch.from_numpy(np.stack([b[0] for b in batch])).pin_memory().to(DEV, non_blocking=True).float()[:, None]
        fh = torch.from_numpy(np.stack([b[1] for b in batch])).to(DEV).float().permute(0, 3, 1, 2)
        fl = Fn.interpolate(fh, size=(H, W), mode="bilinear", align_corners=False)
        sx, sy = sd.homography_grid(Hinv_all[pos:pos + n], H, W, DEV, 1.0, fl)
        Iw = sd.sample(raw, sx, sy)
        m = (sd.sample(raw_mask.expand(n, -1, -1, -1), sx, sy) > 0.99).float()
        x = sd.hp(Iw, m, sigma_hp).view(n, P)
        mv = m.view(n, P)
        vcount.add_(mv.sum(0))
        for k in range(n):                                  # temporal high-pass (EMA), then fold
            xk = x[k]
            ema = xk.clone() if ema is None else ema + alpha * (xk - ema)
            y = (xk - ema) * mv[k]
            ss.add_(y * y)
            t = tt[pos + k]
            for f in families:
                b = int(((t / f.period) % 1.0) * f.B) % f.B
                acc[f.name][b].add_(y)
                cnt[f.name][b] += 1
        pos += n
        core.throttle()

    for item in sd.prefetch(gen(), depth=96):
        batch.append(item)
        if len(batch) == chunk:
            process(batch)
            batch = []
    if batch:
        process(batch)
    torch.cuda.synchronize()
    stream_s = time.time() - T0
    vfrac = (vcount / F).view(H, W)
    valid = vfrac >= minvalid
    sigma = (ss / F).clamp_min(1e-6).sqrt()
    out = dict(tt=tt, Hs=Hs, vfrac=vfrac, valid=valid, sigma=sigma.view(H, W), fs=fs, maps={}, stream_s=stream_s, W=W, H=H)
    for f in families:
        n_b = cnt[f.name].clamp_min(1)
        prof = acc[f.name] / n_b[:, None]                   # (B, P) mean folded profile
        Pf = torch.fft.rfft(prof, dim=0)

        def score(tb):
            tb = torch.as_tensor(tb - tb.mean(), dtype=torch.float32, device=DEV)
            denom = (tb ** 2 / n_b).sum().sqrt()
            Tf = torch.fft.rfft(tb)
            best = torch.full((P,), -1e9, device=DEV)
            for s0 in range(0, P, 262144):
                c = torch.fft.irfft(Pf[:, s0:s0 + 262144] * Tf.conj()[:, None], n=f.B, dim=0)   # (B, chunk)
                best[s0:s0 + 262144] = c.max(0).values
            return (best / (sigma * denom)).view(H, W)
        fm = {lab: score(f.template_bins(w)) for lab, w in f.templates.items()}
        dec = torch.stack([score(f.decoy_bins(c)) for c in f.decoys])
        out["maps"][f.name] = dict(true=fm, decoys=dec)
    out["total_s"] = time.time() - T0
    return out


def nms_values(z, valid, excl=(), r=10):
    """local-maximum values of a map, excluding discs (x, y, radius)."""
    H, W = z.shape
    m = valid.clone()
    if excl:
        yy, xx = torch.meshgrid(torch.arange(H, device=z.device), torch.arange(W, device=z.device), indexing="ij")
        for x, y, rr in excl:
            m &= ((xx - x) ** 2 + (yy - y) ** 2) > rr * rr
    s = torch.where(m, z, torch.full_like(z, -1e9))
    pk = (s == Fn.max_pool2d(s[None, None], 2 * r + 1, 1, r)[0, 0]) & m
    return torch.sort(s[pk], descending=True).values
