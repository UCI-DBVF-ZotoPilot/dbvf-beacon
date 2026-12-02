"""Detector (a): whitened (GLS) square-wave matched filter with motion regressors, a
point-spread spatial template and decoy-calibrated false-alarm rates.

Pipeline per pixel (single channel x = w . stack, w = the LED's channel weights):
 1. Point-spread template: x is smoothed by a Gaussian of sigma `psf` (px), i.e. the
    statistic is matched to a compact blob instead of a single pixel.
 2. Nuisance projection (shared): constant, drift < 0.6 Hz, keyframe impulses + GOP
    sawtooth, and camera position + velocity (from motion.npy-equivalent, recomputed
    from the homographies).
 3. Local misregistration regression (per pixel): Lucas-Kanade shift of 32x32 tiles
    (stride 16) of the luma stack against its temporal mean, interpolated to the pixel;
    the pixel's residual is regressed on (dx, dy) with its own coefficients.
 4. Whitening: residual FFT; the noise PSD per pixel is the 3x3-spatial mean of |X|^2,
    then a running median over +/-3 bins (+/-0.4 Hz) in frequency, ignoring the bins
    emptied by the drift regressors. The running median ignores narrow lines, so an
    LED (or a narrow motion line) does not whiten itself away; broadband red noise is
    removed.
 5. GLS z for every template (group frequency x +/-3 % x 50 phases), bins 0.6-25 Hz:
        z = sum_k Re(S_k* X_k)/P_k / sqrt(sum_k |S_k|^2 / (2 P_k))
    max over templates within each group.
 6. Calibration: false-alarm rate per Mpx.s as a function of score is estimated from
    local maxima of the *decoy* maps (whitening makes decoys exchangeable with the
    target; checked in the harness), giving `fa_rate` and `pfa_frame` maps for the
    target group.

 7. Optional square-wave shape test ("-shape"): z_h is the GLS z of the template's
    harmonic part only (3f, 5f, ...; fundamental band removed) and rho_h the share of
    the whitened template norm in the harmonics, so z_h / rho_h estimates the same
    amplitude as z if the signal really is a square wave, and ~0 for a sinusoid.
    Evaluated at each pixel's best template only (maximizing a shape-penalized score
    over 350 templates lets noise in z_h win: look-elsewhere). With z = r1 z1 + rh zh
    (fundamental band / harmonics, r1^2 + rh^2 = 1), d = rh z1 - r1 zh ~ N(0,1) for a
    true square wave and > 0 for a sinusoid. score = z - k * relu(d - slack), k = 2,
    slack = 2 (penalize only beyond 2 sigma of shape mismatch).

Config names: "gls" (all on), "gls-nomotion", "gls-nopsf", "gls-nowhite" (ablations),
"gls-shape" (with the shape test).
"""
from __future__ import annotations

import math
import sys
from pathlib import Path

import numpy as np
import torch
import torch.nn.functional as Fn

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pipeline"))
import core  # noqa: E402


def camera_motion(Hs, W, H):
    c = np.array([W / 2, H / 2, 1.0])
    return np.array([(h @ c)[:2] / (h @ c)[2] for h in Hs])


def tile_shifts(stack, tile=32, stride=16, chunk=64):
    """LK shift (F, 2, Ht, Wt) of luma tiles vs the temporal mean (reference px)."""
    F, C, H, W = stack.shape
    wl = core.mix_weights(core.W_LUMA, C, stack.device)
    mean = torch.zeros((H, W), device=stack.device)
    for s in range(0, F, chunk):
        mean += (stack[s:s + chunk].float() * wl).sum(1).sum(0)
    mean /= F
    gx = torch.zeros_like(mean)
    gy = torch.zeros_like(mean)
    gx[:, 1:-1] = 0.5 * (mean[:, 2:] - mean[:, :-2])
    gy[1:-1] = 0.5 * (mean[2:] - mean[:-2])
    pool = lambda a: Fn.avg_pool2d(a, tile, stride)  # noqa: E731
    gxx, gxy, gyy = (pool(v[None, None])[0, 0] for v in (gx * gx, gx * gy, gy * gy))
    det = gxx * gyy - gxy * gxy
    reg = 1e-3 * (gxx + gyy) ** 2 + 1e-6
    out = []
    for s in range(0, F, chunk):
        dI = (stack[s:s + chunk].float() * wl).sum(1) - mean          # (f,H,W)
        bx = pool((gx * dI)[:, None])[:, 0]
        by = pool((gy * dI)[:, None])[:, 0]
        # I_t ~ mean - g.d  ->  d = -(G^-1) b
        dx = -(gyy * bx - gxy * by) / (det + reg)
        dy = -(-gxy * bx + gxx * by) / (det + reg)
        out.append(torch.stack([dx, dy], 1))
    return torch.cat(out, 0), (tile, stride)


class GLS:
    def __init__(self, w=core.W_LUMA, hz=1.0, decoys=core.DECOYS, gop=100, psf=1.0, motion=True,
                 white=True, fmax=25.0, med_half=3, phases=50, dfs=None, name="gls", shape=None,
                 shape_slack=2.0, shape_k=2.0):
        self.w, self.hz, self.decoys, self.gop = w, hz, decoys, gop
        self.psf, self.motion, self.white, self.fmax, self.med_half = psf, motion, white, fmax, med_half
        self.phases = phases
        self.shape, self.shape_slack, self.shape_k = shape, shape_slack, shape_k
        self.dfs = np.linspace(-0.03, 0.03, 7) if dfs is None else dfs
        self.name = name

    # ------------------------------------------------------------------ main entry
    def __call__(self, stack, vfrac, tt, Hs=None, rows=24):
        F, C, H, W = stack.shape
        dev = stack.device
        groups = [self.hz, *self.decoys]
        G = len(groups)
        extra = None
        if self.motion and Hs is not None:
            mc = camera_motion(Hs, W, H)
            extra = np.column_stack([mc - mc.mean(0), np.gradient(mc, tt, axis=0)])
        Q = core.nuisance_basis(tt, self.gop, extra=extra)
        Qf = Q.float()
        S, Sn, meta = core.template_bank(tt, groups, Q, dfs=self.dfs, phases=self.phases)
        fps = (F - 1) / (tt[-1] - tt[0])
        freqs = np.fft.rfftfreq(F, 1 / fps)
        kk = np.nonzero((freqs >= 0.6) & (freqs <= self.fmax))[0]
        k0, k1 = int(kk[0]), int(kk[-1]) + 1
        Sf = torch.fft.rfft(S.float(), dim=0)[k0:k1]                  # (K, T)
        Sr, Si = Sf.real.T.contiguous(), Sf.imag.T.contiguous()        # (T, K)
        S2 = (Sf.abs() ** 2).T.contiguous()
        NT = S.shape[1] // G
        if self.shape:
            # harmonic-only part of each template: bins within +/-0.25 Hz of its fundamental zeroed
            ftab = torch.as_tensor(meta[:, 1], dtype=torch.float32, device=dev)
            fk = torch.as_tensor(freqs[k0:k1], dtype=torch.float32, device=dev)
            hm = ((fk[None, :] - ftab[:, None]).abs() > 0.25).float()        # (T, K)
            Shr, Shi, Sh2 = Sr * hm, Si * hm, S2 * hm
        lowbins = torch.as_tensor(freqs[k0:k1] < 0.62, device=dev)
        if self.motion:
            dsh, (tile, stride) = tile_shifts(stack)
            dsh = dsh - (Qf @ (Qf.T @ dsh.reshape(F, -1))).view_as(dsh)   # project nuisance
        zout = torch.empty((G, H, W), device=dev)
        aout = torch.empty((G, H, W), dtype=torch.int32, device=dev)
        halo = 1 + (int(3 * self.psf + 0.5) if self.psf else 0)
        wv = core.mix_weights(self.w, C, dev)
        for y0 in range(0, H, rows):
            y1 = min(H, y0 + rows)
            a0, a1 = max(0, y0 - halo), min(H, y1 + halo)
            x = (stack[:, :, a0:a1].float() * wv).sum(1)                  # (F, R, W)
            if self.psf:
                x = core.blur(x[:, None], self.psf)[:, 0]
            R = a1 - a0
            x = x.reshape(F, -1)
            x = x - Qf @ (Qf.T @ x)
            if self.motion:
                # tile-shift regressors interpolated to these rows
                ys = (torch.arange(a0, a1, device=dev, dtype=torch.float32) - (tile / 2 - 0.5)) / stride
                xs = (torch.arange(W, device=dev, dtype=torch.float32) - (tile / 2 - 0.5)) / stride
                Ht, Wt = dsh.shape[2:]
                gy_, gx_ = torch.meshgrid(2 * ys / max(Ht - 1, 1) - 1, 2 * xs / max(Wt - 1, 1) - 1, indexing="ij")
                grid = torch.stack([gx_, gy_], -1)[None].expand(F, -1, -1, -1)
                D = Fn.grid_sample(dsh, grid, mode="bilinear", padding_mode="border", align_corners=True)
                D = D.reshape(F, 2, -1)                                    # (F,2,P)
                dxx = (D[:, 0] ** 2).sum(0)
                dxy = (D[:, 0] * D[:, 1]).sum(0)
                dyy = (D[:, 1] ** 2).sum(0)
                bx = (D[:, 0] * x).sum(0)
                by = (D[:, 1] * x).sum(0)
                det = dxx * dyy - dxy ** 2 + 1e-9 * (dxx + dyy) + 1e-12
                cx = (dyy * bx - dxy * by) / det
                cy = (-dxy * bx + dxx * by) / det
                x = x - D[:, 0] * cx - D[:, 1] * cy
                del D
            X = torch.fft.rfft(x, dim=0)[k0:k1]                         # (K, P)
            if self.white:
                P2 = (X.abs() ** 2).view(-1, 1, R, W)
                P2 = Fn.avg_pool2d(Fn.pad(P2, (1, 1, 1, 1), mode="replicate"), 3, 1)[:, 0].reshape(X.shape[0], -1)
                P2[lowbins] = float("nan")
                m = self.med_half
                Pp = Fn.pad(P2.T[None], (m, m), mode="replicate")[0]       # (P, K+2m)
                Pm = torch.nanmedian(Pp.unfold(1, 2 * m + 1, 1), dim=2).values.T   # (K, P)
                Pm = torch.nan_to_num(Pm, nan=float("inf")).clamp_min(1e-6)
                Wt_ = 1.0 / Pm
                Wt_[lowbins] = 0.0
            else:
                Wt_ = torch.ones_like(X.real) / (X.abs() ** 2).mean(0, keepdim=True).clamp_min(1e-6)
                Wt_[lowbins] = 0.0
            Xr, Xi = X.real * Wt_, X.imag * Wt_
            Cc = Sr @ Xr + Si @ Xi                                       # (T, P)
            N = S2 @ Wt_
            z = Cc / (0.5 * N).clamp_min(1e-12).sqrt()
            z = z.view(G, NT, -1)
            zm, zi = z.max(1)                                            # (G, P)
            if self.shape:
                # square-wave shape test at each pixel's best template only (no look-elsewhere
                # over templates). z = rho1*z1 + rhoh*zh (fundamental band / harmonics);
                # d = rhoh*z1 - rho1*zh ~ N(0,1) for a square wave, > 0 for a sinusoid.
                ti = (zi + torch.arange(G, device=dev)[:, None] * NT).reshape(-1)      # (G*P,)
                pix = torch.arange(zi.shape[1], device=dev).repeat(G)
                Wg = Wt_[:, pix]                                                       # (K, G*P)
                Xrg, Xig = Xr[:, pix], Xi[:, pix]
                Nf = (S2[ti].T * Wg).sum(0)
                Nh = (Sh2[ti].T * Wg).sum(0)
                Ch = (Shr[ti].T * Xrg + Shi[ti].T * Xig).sum(0)
                Cf = (Sr[ti].T * Xrg + Si[ti].T * Xig).sum(0)
                N1 = (Nf - Nh).clamp_min(1e-12)
                zh = Ch / (0.5 * Nh).clamp_min(1e-12).sqrt()
                z1 = (Cf - Ch) / (0.5 * N1).sqrt()
                rh = (Nh / Nf.clamp_min(1e-12)).clamp(0, 1).sqrt()
                r1 = (1 - rh ** 2).sqrt()
                d = (rh * z1 - r1 * zh).view(G, -1)
                self.last_rho_h = float(rh.median())
                zm = zm - self.shape_k * torch.relu(d - self.shape_slack)
                del Wg, Xrg, Xig
            r0 = y0 - a0
            zout[:, y0:y1] = zm.view(G, R, W)[:, r0:r0 + (y1 - y0)]
            aout[:, y0:y1] = zi.view(G, R, W)[:, r0:r0 + (y1 - y0)].int()
            core.throttle()
        valid = vfrac >= 0.9
        zout = torch.where(valid[None], zout, torch.zeros_like(zout))
        out = dict(score=zout, name=self.name, zarg=aout, meta=meta, groups=groups)
        out.update(self.calibrate(zout, valid, float(tt[-1])))
        return out

    # ------------------------------------------------------------------ decoy calibration
    @staticmethod
    def calibrate(z, valid, duration, nms_r=10, excl=((562, 320, 60),)):
        """FA rate per Mpx.s vs score from decoy-map local maxima. NOTE: the exclusion of
        the held-out real-LED window keeps it out of the calibration as well."""
        G, H, W = z.shape
        yy, xx = torch.meshgrid(torch.arange(H, device=z.device), torch.arange(W, device=z.device), indexing="ij")
        m = valid.clone()
        for ex, ey, er in excl:
            m &= ((xx - ex) ** 2 + (yy - ey) ** 2) > er * er
        dec = []
        for g in range(1, G):
            s = torch.where(m, z[g], torch.full_like(z[g], -1e9))
            pk = (s == Fn.max_pool2d(s[None, None], 2 * nms_r + 1, 1, nms_r)[0, 0]) & m
            dec.append(s[pk])
        dec = torch.sort(torch.cat(dec), descending=True).values
        area = float(m.sum()) / 1e6 * duration * (G - 1)
        cnt = torch.searchsorted(-dec, -z[0].contiguous().view(-1), right=True).view(H, W).float()
        fa_rate = (cnt + 0.5) / area          # +0.5: no zero rates
        frame_area = float(valid.sum()) / 1e6 * duration
        pfa_frame = 1 - torch.exp(-fa_rate * frame_area)
        return dict(fa_rate=fa_rate, pfa_frame=pfa_frame, decoy_max=float(dec[0]), calib_area_mpxs=area)


def from_name(name, w=core.W_LUMA, hz=1.0, **kw):
    # decoys scale with the blink rate; the band reaches at least the 3rd harmonic
    cfg = dict(w=w, hz=hz, name=name, decoys=core.decoys_for(hz), fmax=min(49.0, max(25.0, 3.2 * hz)))
    if "nomotion" in name:
        cfg["motion"] = False
    if "nopsf" in name:
        cfg["psf"] = 0.0
    if "nowhite" in name:
        cfg["white"] = False
    if "shape" in name:
        cfg["shape"] = True
    hs = kw.pop("Hs", None)
    cfg.update(kw)
    det = GLS(**cfg)

    def run(stack, vfrac, tt, Hs=hs):
        return det(stack, vfrac, tt, Hs=Hs)
    run.gls = det
    return run
