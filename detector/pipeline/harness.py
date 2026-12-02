"""Evaluation harness: score a detector on LEDs with known ground truth.

A *detector* is any callable  det(stack, vfrac, tt) -> dict with
    "score": torch (G, H, W)   higher = more LED-like; group 0 = target frequency,
                               groups 1.. = decoy frequencies (may be absent: G = 1)
    "name":  str
and optionally "pfa": torch (H, W) calibrated per-pixel false-alarm probability.

Metrics (all on reference-frame score maps):
- LED score: max of the target score within `hit_r` px of the LED.
- Background: local maxima (NMS radius `nms_r`) of the target map outside every
  injected LED's window (`excl_r`) and outside the held-out real-LED window. These are
  the false-alarm candidates; FA rate = count / (valid Mpx x seconds).
- Pd vs amplitude at thresholds fixed by FA rate (2, 0.5 per Mpx.s, and 0 = above the
  highest background maximum, i.e. no false alarm in the clip). With one 7.5 s clip
  (~3.8 Mpx.s of background after exclusions) the k-th highest maximum is the threshold
  for k = floor(rate x area); rates below ~1/area cannot be resolved.
- ROC (Pd vs FA/Mpx.s) and precision-recall (one candidate per LED).
- Whole-frame rank of each LED: 1 + number of background maxima scoring higher.
The decoy groups give a second, independent background (same exclusions), reported
separately so calibration can be checked.
"""
from __future__ import annotations

import numpy as np
import torch

import core

REAL_LED = (562, 320)


def background_peaks(score_map, valid, exclude_xy_r, nms_r=10):
    H, W = score_map.shape
    yy, xx = torch.meshgrid(torch.arange(H, device=score_map.device), torch.arange(W, device=score_map.device),
                            indexing="ij")
    m = valid.clone()
    for x, y, r in exclude_xy_r:
        x0, x1, y0, y1 = max(0, int(x - r)), min(W, int(x + r + 1)), max(0, int(y - r)), min(H, int(y + r + 1))
        sub = ((xx[y0:y1, x0:x1] - x) ** 2 + (yy[y0:y1, x0:x1] - y) ** 2) <= r * r
        m[y0:y1, x0:x1] &= ~sub
    s = torch.where(m, score_map, torch.full_like(score_map, -1e9))
    pooled = torch.nn.functional.max_pool2d(s[None, None], 2 * nms_r + 1, 1, nms_r)[0, 0]
    pk = (s == pooled) & m
    return s[pk].float().cpu().numpy(), int(m.sum())


def evaluate(out, leds, vfrac, duration_s, hit_r=2, excl_r=15, nms_r=10, real_excl_r=60,
             fa_levels=(2.0, 0.5, 0.0), extra_excl=()):
    score = out["score"]
    G, H, W = score.shape
    valid = vfrac >= 0.9
    excl = [(led.x, led.y, excl_r) for led in leds] + [(*REAL_LED, real_excl_r)] + list(extra_excl)
    bg, n_valid = background_peaks(score[0], valid, excl, nms_r)
    area_mpxs = n_valid / 1e6 * duration_s
    led_s = []
    for led in leds:
        ix, iy = int(round(led.x)), int(round(led.y))
        led_s.append(float(score[0, max(0, iy - hit_r):iy + hit_r + 1, max(0, ix - hit_r):ix + hit_r + 1].max()))
    led_s = np.array(led_s)
    bg_sorted = np.sort(bg)[::-1]
    rank = 1 + np.searchsorted(-bg_sorted, -led_s, side="left")
    thr = {}
    for fa in fa_levels:
        k = int(np.floor(fa * area_mpxs))   # allowed false alarms in this clip
        thr[fa] = float(bg_sorted[k]) if k < len(bg_sorted) else float(bg_sorted[-1])
    dec = None
    if G > 1:
        dec_all = []
        for g in range(1, G):
            b, _ = background_peaks(score[g], valid, excl, nms_r)
            dec_all.append(b)
        dec = np.concatenate(dec_all)
    # ROC: thresholds over the union of scores
    ts = np.unique(np.r_[led_s, bg])[::-1]
    pd = np.array([(led_s >= t).mean() for t in ts])
    far = np.array([(bg >= t).sum() / area_mpxs for t in ts])
    prec = np.array([((led_s >= t).sum()) / max((led_s >= t).sum() + (bg >= t).sum(), 1) for t in ts])
    return dict(name=out.get("name", "?"), n_decoy=G - 1, led_score=led_s, rank=rank, bg=bg, decoy_bg=dec,
                area_mpxs=area_mpxs, thr=thr, roc=(far, pd, ts), pr=(pd, prec))


def pd_table(res, leds, key="amp", bins=None):
    """Pd at each fixed-FA threshold, binned by an LED attribute (amp or contrast)."""
    vals = np.array([led.amp if key == "amp" else led.meta.get(key, np.nan) for led in leds])
    if bins is None:
        bins = np.unique(vals)
        groups = [(b, vals == b) for b in bins]
    else:
        groups = [((lo, hi), (vals >= lo) & (vals < hi)) for lo, hi in zip(bins[:-1], bins[1:])]
    rows = []
    for b, m in groups:
        if m.sum() == 0:
            continue
        row = dict(bin=b, n=int(m.sum()), median_rank=float(np.median(res["rank"][m])),
                   rank1=float((res["rank"][m] == 1).mean()))
        for fa, t in res["thr"].items():
            row[f"pd@{fa}"] = float((res["led_score"][m] >= t).mean())
        rows.append(row)
    return rows


def fa_rate_at(res, t):
    return float((res["bg"] >= t).sum() / res["area_mpxs"])


def summary_line(res):
    s = f"{res['name']}: bg maxima {len(res['bg'])} over {res['area_mpxs']:.2f} Mpx.s; thresholds " + \
        ", ".join(f"FA {fa}/Mpx.s -> {t:.2f}" for fa, t in res["thr"].items())
    if res["decoy_bg"] is not None:
        # calibration check: FA rate of decoy maps at the target-derived thresholds
        s += "; decoy-map FA/Mpx.s at those thresholds: " + ", ".join(
            f"{(res['decoy_bg'] >= t).sum() / (res['area_mpxs'] * res['n_decoy']):.3f}" for t in res["thr"].values())
    return s
