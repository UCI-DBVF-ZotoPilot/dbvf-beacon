"""GPU LED detector: stabilize (homography + cached flow), spatial high-pass, then a
per-pixel regression matched filter for a 50%-duty square wave at unknown phase and
slightly-unknown frequency, with nuisance regressors (slow drift, keyframe artifacts)
and decoy frequencies for an empirical false-alarm level.

usage: gpu_detect.py WORK [--roi x0 y0 x1 y1] [--hz 1.0] [--gop 100] [--reuse]
Writes WORK/gpu/*.npy and prints candidates.
"""
import argparse
import time
from pathlib import Path

import numpy as np
import torch
import torch.nn.functional as Fn

ap = argparse.ArgumentParser()
ap.add_argument("work")
ap.add_argument("--roi", type=int, nargs=4, default=None, help="x0 y0 x1 y1 in reference-frame px")
ap.add_argument("--hz", type=float, default=1.0)
ap.add_argument("--sigma", type=float, default=4.0, help="spatial high-pass sigma (px)")
ap.add_argument("--phases", type=int, default=50)
ap.add_argument("--reuse", action="store_true", help="reuse cached stabilized stack")
ap.add_argument("--gop", type=int, default=100, help="encoder keyframe interval in frames (nuisance regressors)")
args = ap.parse_args()
work = Path(args.work)
out = work / "gpu"
out.mkdir(exist_ok=True)
dev = torch.device("cuda")
t0 = time.time()

t = np.load(work / "t.npy")
F = len(t)
Hs = np.load(work / "homographies.npy")
bgr_np = np.load(work / "bgr.npy", mmap_mode="r")
_, H, W, _ = bgr_np.shape
CH = ["B", "G", "R", "Rchroma"]


def gauss_kernel(sigma):
    r = int(3 * sigma + 0.5)
    x = torch.arange(-r, r + 1, device=dev, dtype=torch.float32)
    k = torch.exp(-0.5 * (x / sigma) ** 2)
    return k / k.sum(), r


def blur(x, sigma):  # x (N,1,H,W)
    k, r = gauss_kernel(sigma)
    x = Fn.conv2d(Fn.pad(x, (r, r, 0, 0), mode="replicate"), k.view(1, 1, 1, -1))
    return Fn.conv2d(Fn.pad(x, (0, 0, r, r), mode="replicate"), k.view(1, 1, -1, 1))


stack_path = out / "stack_hp.npy"
mask_path = out / "valid_frac.npy"
if args.reuse and stack_path.exists():
    stack = torch.from_numpy(np.load(stack_path)).to(dev)  # (F,4,H,W) fp16
    vfrac = torch.from_numpy(np.load(mask_path)).to(dev)
    print(f"reused stack {tuple(stack.shape)}")
else:
    flow = np.load(work / "flow_half.npy", mmap_mode="r")
    stack = torch.empty((F, 4, H, W), dtype=torch.float16, device=dev)
    vcount = torch.zeros((H, W), device=dev)
    ys, xs = torch.meshgrid(torch.arange(H, device=dev, dtype=torch.float32),
                            torch.arange(W, device=dev, dtype=torch.float32), indexing="ij")
    Hinv = torch.from_numpy(np.linalg.inv(Hs)).float().to(dev)
    masks = torch.empty((F, H, W), dtype=torch.bool, device=dev)
    for i in range(F):
        fr = torch.from_numpy(np.ascontiguousarray(bgr_np[i])).to(dev).permute(2, 0, 1).float()[None]
        fl = torch.from_numpy(np.asarray(flow[i], dtype=np.float32)).to(dev).permute(2, 0, 1)[None]
        fl = Fn.interpolate(fl, size=(H, W), mode="bilinear", align_corners=False)[0]
        px, py = xs + fl[0], ys + fl[1]
        h = Hinv[i]
        den = h[2, 0] * px + h[2, 1] * py + h[2, 2]
        sx = (h[0, 0] * px + h[0, 1] * py + h[0, 2]) / den
        sy = (h[1, 0] * px + h[1, 1] * py + h[1, 2]) / den
        m = (sx >= 3) & (sx <= W - 4) & (sy >= 3) & (sy <= H - 4)
        grid = torch.stack([2 * sx / (W - 1) - 1, 2 * sy / (H - 1) - 1], -1)[None]
        wb = Fn.grid_sample(fr, grid, mode="bilinear", padding_mode="zeros", align_corners=True)[0]
        chroma = wb[2] - 0.5 * (wb[0] + wb[1])
        x4 = torch.cat([wb, chroma[None]], 0)[:, None]  # (4,1,H,W)
        mf = m.float()[None, None]
        # normalized-convolution high-pass so out-of-view areas don't leak in
        bl = blur(x4 * mf, args.sigma) / blur(mf, args.sigma).clamp_min(1e-3)
        hp = (x4 - bl)[:, 0] * mf[0]
        stack[i] = hp.half()
        masks[i] = m
        vcount += mf[0, 0]
    vfrac = vcount / F
    # impute out-of-view samples with that pixel's mean of in-view samples
    for c in range(4):
        s = stack[:, c].float()
        mean = (s * masks).sum(0) / masks.sum(0).clamp_min(1)
        stack[:, c] = torch.where(masks, s, mean[None]).half()
    del masks
    np.save(stack_path, stack.cpu().numpy())
    np.save(mask_path, vfrac.cpu().numpy())
    print(f"stabilized + high-passed {F} frames in {time.time()-t0:.1f}s")

# ---- design: nuisance basis Q, templates S
tt = torch.from_numpy(t - t[0]).double().to(dev)
span = float(tt[-1])
fidx = torch.arange(F, device=dev)
nuis = [torch.ones(F, device=dev, dtype=torch.float64)]
for k in range(1, int(2 * span * 0.6) + 1):  # cosines below 0.6 Hz
    nuis.append(torch.cos(np.pi * k * tt / span))
for j in range(3):  # keyframe impulses: frames 0,1,2 of each GOP
    nuis.append(((fidx % args.gop) == j).double())
nuis.append((fidx % args.gop).double() / args.gop - 0.5)  # GOP sawtooth
Q, _ = torch.linalg.qr(torch.stack(nuis, 1))
p = Q.shape[1]

dfs = torch.linspace(-0.03, 0.03, 7, dtype=torch.float64, device=dev)
phis = torch.arange(args.phases, dtype=torch.float64, device=dev) / args.phases
groups = [args.hz, 0.71, 0.83, 1.21, 1.37, 1.53]  # first = target, rest = decoys
S = []
for g in groups:
    for d in dfs:
        f = g * (1 + d)
        cyc = (tt[:, None] * f - phis[None, :]) % 1.0
        S.append((cyc < 0.5).double())  # ON during first half of each cycle after phi/f
S = torch.cat(S, 1)  # (F, G*7*P)
S = S - Q @ (Q.T @ S)
Sn = S / S.norm(dim=0, keepdim=True)
Sn16 = Sn.T.contiguous().float()
NG, NT = len(groups), 7 * args.phases
dof = F - p - 1
print(f"nuisance regressors {p}, templates {Sn.shape[1]}, dof {dof}")

# ---- per-channel, chunked matched filter
P = H * W
CHUNK = 49152
zbest = torch.empty((4, NG, P), device=dev)
abest = torch.empty((4, P), device=dev)
ibest = torch.empty((4, P), dtype=torch.int32, device=dev)
Qf = Q.float()
for c in range(4):
    X = stack[:, c].reshape(F, P)
    for s0 in range(0, P, CHUNK):
        x = X[:, s0:s0 + CHUNK].float()
        x = x - Qf @ (Qf.T @ x)
        r2 = (x * x).sum(0)
        C = Sn16 @ x  # (T, n)
        var = (r2[None] - C * C).clamp_min(1e-6) / dof
        z = (C / var.sqrt()).view(NG, NT, -1)
        zm, zi = z.max(1)
        zbest[c, :, s0:s0 + CHUNK] = zm
        ci = zi[0]
        ibest[c, s0:s0 + CHUNK] = ci.int()
        # on-off amplitude for the best target template: C / ||S_orth|| (un-normalized)
        Craw = C.view(NG, NT, -1)[0].gather(0, ci[None])[0]
        nrm = S.norm(dim=0)[:NT].float()[ci]
        abest[c, s0:s0 + CHUNK] = Craw / nrm
torch.cuda.synchronize()
print(f"matched filter done in {time.time()-t0:.1f}s total")

zt = zbest[:, 0].view(4, H, W)
zd = zbest[:, 1:].amax(1).view(4, H, W)
valid = (vfrac >= 0.9)
zt = torch.where(valid[None], zt, torch.zeros_like(zt))
zd = torch.where(valid[None], zd, torch.zeros_like(zd))
np.save(out / "z_target.npy", zt.cpu().numpy())
np.save(out / "z_decoy.npy", zd.cpu().numpy())
np.save(out / "amp.npy", abest.view(4, H, W).cpu().numpy())
np.save(out / "tmpl_idx.npy", ibest.view(4, H, W).cpu().numpy())

roi = torch.zeros((H, W), dtype=torch.bool, device=dev)
if args.roi:
    x0, y0, x1, y1 = args.roi
    roi[y0:y1, x0:x1] = True
else:
    roi[:] = True
region = valid & roi
print(f"\nsearch region: {'ROI ' + str(args.roi) if args.roi else 'whole frame'}, {int(region.sum())} valid px")
for c in range(4):
    a, b = zt[c][region], zd[c][region]
    print(f"  {CH[c]:8s} max z @{args.hz}Hz = {a.max():6.2f}   max z @decoys = {b.max():6.2f}   "
          f"p99.9 target {torch.quantile(a[::7].float(), 0.999):.2f}")


def describe(c, y, x):
    i = int(ibest[c, y * W + x])
    df = float(dfs[i // args.phases])
    ph = float(phis[i % args.phases])
    f = args.hz * (1 + df)
    on_start = (ph / f) % (1 / f)  # first ON edge time (s) after clip start
    return f, on_start


print("\ntop candidates (target z minus best decoy z at the same pixel = 'margin'):")
for c in (3, 2):
    sc = torch.where(region, zt[c] - 0.5 * zd[c], torch.full_like(zt[c], -1e9)).clone()
    print(f" channel {CH[c]}:")
    for r in range(10):
        idx = int(torch.argmax(sc))
        y, x = divmod(idx, W)
        f, on = describe(c, y, x)
        zz = [float(zt[k, y, x]) for k in range(4)]
        amp = [float(abest[k, y * W + x]) for k in range(4)]
        print(f"   #{r} x={x:4d} y={y:3d} z={zz[c]:5.1f} decoy={float(zd[c, y, x]):5.1f} "
              f"f={f:.3f}Hz first-ON={on:.2f}s  z(BGRc)={np.round(zz,1)} onoff DN(BGRc)={np.round(amp,2)}")
        y0, y1, x0_, x1_ = max(0, y - 15), y + 16, max(0, x - 15), x + 16
        sc[y0:y1, x0_:x1_] = -1e9
print(f"\ntotal {time.time()-t0:.1f}s")
