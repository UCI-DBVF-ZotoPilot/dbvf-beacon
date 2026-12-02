"""Shared building blocks for detection, injection and evaluation (GPU, PyTorch).

The original scripts (gpu_detect.py etc.) are left as they were; new code imports
from here so that stabilization, the nuisance design and the matched filter are
defined once.

Conventions
- Coordinates are reference-frame pixels (x right, y down), reference = middle frame.
- A "stack" is the stabilized, spatially high-passed video, shape (F, C, H, W),
  float16 on the GPU, channels in BGR order.
- tt is time in seconds from the first frame.
"""
from __future__ import annotations

import math
import os
import time
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import torch
import torch.nn.functional as Fn

DEV = torch.device("cuda" if torch.cuda.is_available() else "cpu")
DECOYS = (0.71, 0.83, 1.21, 1.37, 1.53)


def decoys_for(hz):
    """Decoy frequencies scaled to the blink rate (none is a harmonic or sub-harmonic)."""
    return tuple(round(hz * d, 4) for d in DECOYS)
# Seconds to idle after each GPU chunk (env BEACON_THROTTLE). Lowers average GPU power;
# added after the dev laptop crashed twice under sustained CPU+GPU load (2026-11-18).
THROTTLE = float(os.environ.get("BEACON_THROTTLE", "0"))


# Cap this process's share of GPU memory (env BEACON_GPU_FRAC, default 0.7). On Windows
# an over-full GPU silently spills into system RAM (this pushed commit to ~66 GB and is
# the likely cause of the 2026-11-18 crashes); with a cap we get a clean OOM instead.
GPU_FRAC = float(os.environ.get("BEACON_GPU_FRAC", "0.7"))
if torch.cuda.is_available() and 0 < GPU_FRAC < 1:
    torch.cuda.set_per_process_memory_fraction(GPU_FRAC)


def throttle():
    if THROTTLE > 0:
        if torch.cuda.is_available():
            torch.cuda.synchronize()
        time.sleep(THROTTLE)


# ----------------------------------------------------------------------------- clip I/O
@dataclass
class Clip:
    work: Path
    t: np.ndarray            # (F,) seconds from the container
    Hs: np.ndarray           # (F,3,3) frame -> reference
    bgr: np.ndarray          # (F,H,W,3) uint8 memmap
    flow: np.ndarray         # (F,H/2,W/2,2) float16 memmap

    @property
    def tt(self):
        return self.t - self.t[0]

    @property
    def shape(self):
        return self.bgr.shape[:3]

    @property
    def fps(self):
        return (len(self.t) - 1) / (self.t[-1] - self.t[0])


def load_clip(work) -> Clip:
    work = Path(work)
    return Clip(work, np.load(work / "t.npy"), np.load(work / "homographies.npy"),
                np.load(work / "bgr.npy", mmap_mode="r"), np.load(work / "flow_half.npy", mmap_mode="r"))


# ----------------------------------------------------------------------------- filters
def gauss_kernel(sigma, dev=DEV):
    r = int(3 * sigma + 0.5)
    x = torch.arange(-r, r + 1, device=dev, dtype=torch.float32)
    k = torch.exp(-0.5 * (x / sigma) ** 2)
    return k / k.sum(), r


def blur(x, sigma):
    """Separable Gaussian blur of (N,1,H,W), replicate padding."""
    k, r = gauss_kernel(sigma, x.device)
    x = Fn.conv2d(Fn.pad(x, (r, r, 0, 0), mode="replicate"), k.view(1, 1, 1, -1))
    return Fn.conv2d(Fn.pad(x, (0, 0, r, r), mode="replicate"), k.view(1, 1, -1, 1))


# ----------------------------------------------------------------------------- stabilization
def raw_to_ref_grid(clip: Clip, i, dev=DEV):
    """For frame i: sample positions (sx, sy) in the raw frame for every reference pixel,
    and the in-view mask. Uses homography + cached residual flow (as gpu_detect.py)."""
    F, H, W = clip.shape
    ys, xs = torch.meshgrid(torch.arange(H, device=dev, dtype=torch.float32),
                            torch.arange(W, device=dev, dtype=torch.float32), indexing="ij")
    fl = torch.from_numpy(np.asarray(clip.flow[i], dtype=np.float32)).to(dev).permute(2, 0, 1)[None]
    fl = Fn.interpolate(fl, size=(H, W), mode="bilinear", align_corners=False)[0]
    px, py = xs + fl[0], ys + fl[1]
    h = torch.from_numpy(np.linalg.inv(clip.Hs[i])).float().to(dev)
    den = h[2, 0] * px + h[2, 1] * py + h[2, 2]
    sx = (h[0, 0] * px + h[0, 1] * py + h[0, 2]) / den
    sy = (h[1, 0] * px + h[1, 1] * py + h[1, 2]) / den
    m = (sx >= 3) & (sx <= W - 4) & (sy >= 3) & (sy <= H - 4)
    return sx, sy, m


def stabilize(clip: Clip, frames=None, sigma=4.0, dev=DEV, keep_lowpass=False):
    """Stabilize + normalized-convolution high-pass. frames: optional sequence/callable of
    (H,W,3) uint8 BGR frames replacing clip.bgr (e.g. an injected or re-encoded clip).
    Returns stack (F,3,H,W) fp16, vfrac (H,W) and optionally the low-passed gray
    reference-frame mean image (for gradients / categories)."""
    F, H, W = clip.shape
    first = frames(0) if callable(frames) else (clip.bgr[0] if frames is None else frames[0])
    C = 1 if np.ndim(first) == 2 else 3          # 1 = luma / mono stack
    stack = torch.empty((F, C, H, W), dtype=torch.float16, device=dev)
    masks = torch.empty((F, H, W), dtype=torch.bool, device=dev)
    mean_img = torch.zeros((C, H, W), device=dev)
    for i in range(F):
        fr_np = frames(i) if callable(frames) else (clip.bgr[i] if frames is None else frames[i])
        fr = torch.from_numpy(np.array(fr_np, copy=True)).to(dev).float()
        fr = (fr[None] if C == 1 else fr.permute(2, 0, 1))[None]
        sx, sy, m = raw_to_ref_grid(clip, i, dev)
        grid = torch.stack([2 * sx / (W - 1) - 1, 2 * sy / (H - 1) - 1], -1)[None]
        wb = Fn.grid_sample(fr, grid, mode="bilinear", padding_mode="zeros", align_corners=True)[0]
        mf = m.float()[None, None]
        x3 = wb[:, None]
        bl = blur(x3 * mf, sigma) / blur(mf, sigma).clamp_min(1e-3)
        stack[i] = ((x3 - bl)[:, 0] * mf[0]).half()
        masks[i] = m
        mean_img += wb * mf[0]
        if i % 50 == 49:
            throttle()
    cnt = masks.sum(0)
    vfrac = cnt.float() / F
    mean_img /= cnt.clamp_min(1)
    for c in range(C):              # row chunks: no full-stack float32 temporaries
        for r in range(0, H, 32):
            s = stack[:, c, r:r + 32].float()
            mk = masks[:, r:r + 32]
            mu = (s * mk).sum(0) / cnt[r:r + 32].clamp_min(1)
            stack[:, c, r:r + 32] = torch.where(mk, s, mu[None]).half()
    del masks
    return (stack, vfrac, mean_img) if keep_lowpass else (stack, vfrac)


# ----------------------------------------------------------------------------- design
def nuisance_basis(tt, gop=100, drift_hz=0.6, extra=None, dev=DEV):
    """Orthonormal nuisance basis Q (F,p): constant, cosines below drift_hz, keyframe
    impulses (frames 0..2 of each GOP) and a GOP sawtooth, plus optional extra columns."""
    F = len(tt)
    tt_t = torch.as_tensor(tt, dtype=torch.float64, device=dev)
    span = float(tt[-1])
    fidx = torch.arange(F, device=dev)
    cols = [torch.ones(F, device=dev, dtype=torch.float64)]
    for k in range(1, int(2 * span * drift_hz) + 1):
        cols.append(torch.cos(math.pi * k * tt_t / span))
    if gop and gop >= 3:
        for j in range(3):
            cols.append(((fidx % gop) == j).double())
        cols.append((fidx % gop).double() / gop - 0.5)
    if extra is not None:
        for e in np.asarray(extra, dtype=np.float64).reshape(F, -1).T:
            cols.append(torch.as_tensor(e, dtype=torch.float64, device=dev))
    Q, _ = torch.linalg.qr(torch.stack(cols, 1))
    return Q


def square_wave(tt, f, phase, duty=0.5):
    """1 while ON. phase in cycles: ON starts at t = phase / f (mod 1/f)."""
    return (((np.asarray(tt) * f - phase) % 1.0) < duty).astype(np.float64)


def template_bank(tt, groups, Q, dfs=None, phases=50, duty=0.5, dev=DEV):
    """Square-wave templates for each group frequency x frequency offsets x phases,
    nuisance-projected. Returns S (F,T) projected, Sn unit-norm, and an index table
    (group, f, phase) per template."""
    if dfs is None:
        dfs = np.linspace(-0.03, 0.03, 7)
    tt_t = torch.as_tensor(tt, dtype=torch.float64, device=dev)
    phis = torch.arange(phases, dtype=torch.float64, device=dev) / phases
    S, meta = [], []
    for gi, g in enumerate(groups):
        for d in dfs:
            f = g * (1 + d)
            cyc = (tt_t[:, None] * f - phis[None, :]) % 1.0
            S.append((cyc < duty).double())
            meta += [(gi, f, float(p)) for p in phis]
    S = torch.cat(S, 1)
    S = S - Q @ (Q.T @ S)
    nrm = S.norm(dim=0, keepdim=True)
    return S, S / nrm, np.array(meta)


def matched_filter(X, Q, Sn, n_groups, chunk=49152):
    """OLS regression matched filter (as gpu_detect.py). X (F,P) float16/32 on GPU.
    Returns zmax (G,P) per group, argmax template within group (G,P) and the residual
    variance-normalized statistic definition: z = C / sqrt((|x|^2 - C^2)/dof)."""
    F, P = X.shape
    p = Q.shape[1]
    dof = F - p - 1
    Qf = Q.float()
    Snf = Sn.T.contiguous().float()
    NT = Snf.shape[0] // n_groups
    zmax = torch.empty((n_groups, P), device=X.device)
    zarg = torch.empty((n_groups, P), dtype=torch.int32, device=X.device)
    for s0 in range(0, P, chunk):
        x = X[:, s0:s0 + chunk].float()
        x = x - Qf @ (Qf.T @ x)
        r2 = (x * x).sum(0)
        C = Snf @ x
        var = (r2[None] - C * C).clamp_min(1e-6) / dof
        z = (C / var.sqrt()).view(n_groups, NT, -1)
        zm, zi = z.max(1)
        zmax[:, s0:s0 + chunk] = zm
        zarg[:, s0:s0 + chunk] = zi.int()
        throttle()
    return zmax, zarg


def mix_weights(w, C, dev):
    """(1,C,1,1) channel weights; a single-channel (luma / mono) stack uses weight 1."""
    if C == 1:
        return torch.ones((1, 1, 1, 1), dtype=torch.float32, device=dev)
    return torch.as_tensor(w, dtype=torch.float32, device=dev).view(1, C, 1, 1)


def channel_mix(stack, w, s0=None, s1=None):
    """Weighted channel combination of a (F,3,H,W) stack -> (F,H*W) float32 (optionally
    only rows s0:s1 of H, to bound memory)."""
    w = mix_weights(w, stack.shape[1], stack.device)
    sub = stack if s0 is None else stack[:, :, s0:s1]
    F_, _, R, Wd = sub.shape
    out = torch.empty((F_, R, Wd), dtype=torch.float32, device=stack.device)
    step = 16   # rows per chunk: never materialize a float32 copy of the whole stack (8 GB)
    for r in range(0, R, step):
        out[:, r:r + step] = (sub[:, :, r:r + step].float() * w).sum(1)
    return out.reshape(F_, -1)


W_LUMA = (0.114, 0.587, 0.299)   # BGR order, BT.601
W_R = (0.0, 0.0, 1.0)


# ----------------------------------------------------------------------------- peaks
def nms_peaks(score, k, radius=10, valid=None):
    """Top-k local maxima of a (H,W) torch map with square suppression radius."""
    s = score.clone()
    if valid is not None:
        s[~valid] = -1e9
    pooled = Fn.max_pool2d(s[None, None], 2 * radius + 1, 1, radius)[0, 0]
    cand = (s == pooled) & (s > -1e8)
    ys, xs = torch.nonzero(cand, as_tuple=True)
    vals = s[ys, xs]
    order = torch.argsort(vals, descending=True)
    out = []
    taken = []
    for j in order.tolist():
        y, x = int(ys[j]), int(xs[j])
        if any(abs(y - a) <= radius and abs(x - b) <= radius for a, b in taken):
            continue
        taken.append((y, x))
        out.append((x, y, float(vals[j])))
        if len(out) >= k:
            break
    return out
