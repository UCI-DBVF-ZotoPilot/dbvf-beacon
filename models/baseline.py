"""Baseline detectors (the original gpu_detect.py statistic) in the harness interface.

ols_z:      raw OLS matched-filter z, max over phase and +/-3 % frequency, per group.
ols_margin: z of a group minus 0.5 x the best z of the other groups (gpu_detect.py's
            ranking score), computed symmetrically for every group so the decoy maps
            remain a fair background.
"""
import sys
from pathlib import Path

import torch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pipeline"))
import core  # noqa: E402


def ols(w=core.W_LUMA, hz=1.0, gop=100, decoys=None, margin=False):
    groups = [hz, *(core.decoys_for(hz) if decoys is None else decoys)]

    def det(stack, vfrac, tt):
        F, C, H, W = stack.shape
        Q = core.nuisance_basis(tt, gop)
        S, Sn, meta = core.template_bank(tt, groups, Q)
        zmax, zarg = core.matched_filter(core.channel_mix(stack, w), Q, Sn, len(groups))
        z = zmax.view(len(groups), H, W)
        if margin:
            sc = torch.empty_like(z)
            for g in range(len(groups)):
                others = torch.cat([z[:g], z[g + 1:]]).amax(0)
                sc[g] = z[g] - 0.5 * others
        else:
            sc = z
        return dict(score=sc, name="ols_margin" if margin else "ols_z", zarg=zarg.view(len(groups), H, W),
                    meta=meta, groups=groups)
    return det
