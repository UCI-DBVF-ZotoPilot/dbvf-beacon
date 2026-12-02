"""Detector (b): gradient-boosted classifier on per-candidate features.

Stage 1 (candidates): the statistical detector (a) (`gls-shape`) is run for the target
and decoy frequencies; its strongest local maxima per group are candidates.
Stage 2 (features): pipeline/features.py at each candidate's own best (f, phase), plus
the GLS score, the best GLS score of the *other* groups at that pixel, and the GLS
shape-penalty-free z. All features are frequency-relative and channel-agnostic, so the
same model applies to any LED colour (via the channel weights w) and blink rate.
Stage 3 (classifier): sklearn HistGradientBoostingClassifier -> log-odds score.
Calibration: false-alarm rate per Mpx.s vs score from the decoy-group candidates (the
decoys are a valid null because features are frequency-relative).

Trained models: models/trained/<name>.pkl (+ <name>.json with config and provenance).
"""
from __future__ import annotations

import json
import pickle
import sys
import time
from pathlib import Path

import numpy as np
import torch
import torch.nn.functional as Fn

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pipeline"))
sys.path.insert(0, str(ROOT / "models"))
import core  # noqa: E402
import features as feats  # noqa: E402
import stat_detector  # noqa: E402

EXTRA = ["gls_score", "gls_other_max", "gls_margin"]
ALL_FEATURES = feats.FEATURES + EXTRA
DROP = ["z_ols"]   # raw OLS z: badly calibrated, scene-scale dependent (Phase 1)


def candidates(gls_out, vfrac, k_target=2500, k_decoy=600, nms=5, excl=((562, 320, 60),)):
    z = gls_out["score"]
    G, H, W = z.shape
    yy, xx = torch.meshgrid(torch.arange(H, device=z.device), torch.arange(W, device=z.device), indexing="ij")
    m = vfrac >= 0.9
    for ex, ey, er in excl:
        m &= ((xx - ex) ** 2 + (yy - ey) ** 2) > er * er
    NT = gls_out["meta"].shape[0] // G
    out = []
    for g in range(G):
        k = k_target if g == 0 else k_decoy
        other = torch.cat([z[:g], z[g + 1:]]).amax(0)
        for x, y, s in core.nms_peaks(z[g], k, radius=nms, valid=m):
            ti = g * NT + int(gls_out["zarg"][g, y, x])
            _, f, ph = gls_out["meta"][ti]
            out.append((x, y, g, float(f), float(ph), s, float(other[y, x])))
    return out


def featurize(fx, cands):
    rows = []
    for x, y, g, f, ph, s, om in cands:
        d = fx(x, y, f, ph)
        d.update(gls_score=s, gls_other_max=om, gls_margin=s - om)
        rows.append([d[k] for k in ALL_FEATURES])
    return np.asarray(rows, dtype=np.float32)


def make_fx(stack, w, tt, mean_gray, Hs):
    F, C, H, W = stack.shape
    X = core.channel_mix(stack, w).view(F, H, W)
    Q = core.nuisance_basis(tt)
    motion = stat_detector.camera_motion(Hs, W, H)
    return feats.FeatureExtractor(X, Q, tt, mean_gray, motion)


class LearnedDetector:
    def __init__(self, model, cols, w=core.W_LUMA, hz=1.0, name="learned", k_target=2500, k_decoy=600,
                 mean_gray=None, Hs=None):
        self.model, self.cols, self.w, self.hz, self.name = model, cols, w, hz, name
        self.k_target, self.k_decoy = k_target, k_decoy
        self.mean_gray, self.Hs = mean_gray, Hs

    def __call__(self, stack, vfrac, tt, return_cands=False):
        F, C, H, W = stack.shape
        gls = stat_detector.GLS(w=self.w, hz=self.hz, shape=True, name="gls-shape",
                                decoys=core.decoys_for(self.hz), fmax=min(49.0, max(25.0, 3.2 * self.hz)))
        go = gls(stack, vfrac, tt, Hs=self.Hs)
        # no exclusion window at inference: the held-out real LED must be scorable
        # (the window applies only to training and to the decoy calibration below)
        cands = candidates(go, vfrac, self.k_target, self.k_decoy, excl=())
        fx = make_fx(stack, self.w, tt, self.mean_gray, self.Hs)
        Xf = featurize(fx, cands)
        idx = [ALL_FEATURES.index(c) for c in self.cols]
        logit = self.model.decision_function(Xf[:, idx])
        G = go["score"].shape[0]
        sc = torch.full((G, H, W), -30.0, device=stack.device)
        for (x, y, g, *_), l in zip(cands, logit):
            sc[g, y, x] = float(l)
        out = dict(score=sc, name=self.name, gls=go)
        out.update(stat_detector.GLS.calibrate(sc, vfrac >= 0.9, float(tt[-1])))
        if return_cands:
            out["cands"], out["features"], out["logit"] = cands, Xf, logit
        return out

    def save(self, path, provenance):
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path.with_suffix(".pkl"), "wb") as fh:
            pickle.dump(dict(model=self.model, cols=self.cols, w=self.w, hz=self.hz), fh)
        json.dump(dict(name=self.name, cols=self.cols, w=list(self.w), hz=self.hz, **provenance),
                  open(path.with_suffix(".json"), "w"), indent=1, default=str)


def load(path, mean_gray, Hs, name=None, **kw):
    with open(Path(path).with_suffix(".pkl"), "rb") as fh:
        d = pickle.load(fh)
    return LearnedDetector(d["model"], d["cols"], w=kw.get("w", d["w"]), hz=kw.get("hz", d["hz"]),
                           name=name or Path(path).stem, mean_gray=mean_gray, Hs=Hs)


def from_name(name, w=None, hz=1.0, work=None, **kw):
    work = Path(work)
    mi = np.load(work / "core" / "mean_img.npy")
    mean_gray = 0.114 * mi[0] + 0.587 * mi[1] + 0.299 * mi[2]
    Hs = np.load(work / "homographies.npy")
    det = load(ROOT / "models" / "trained" / name, mean_gray, Hs, name=name, hz=hz)
    if w is not None:
        det.w = w
    return det
