"""Deterministic injection sites for the simulation studies (shared by
experiments/code_study.py and the mock-trial renderer, so a render reproduces exactly the
codes and phases that were injected).

build_sites(vf, amps, sites_per, seed) -> list of dicts with x, y (reference px), kind,
amp, and leds = [(dx, dy, codes.Waveform), ...]. The random draws are in the same order
as the original code_study.py implementation (seed 3 results remain reproducible).
"""
import numpy as np

import codes

KINDS = ["square_1Hz", "square_12.3Hz", "mseq63_25cps", "manch_mseq31_25cps", "gold4_constellation",
         "shared4_constellation"]


def build_sites(vf, amps, sites_per, seed, spacing=42, margin=40):
    rng = np.random.default_rng(seed)
    lib = codes.library()
    gold = [codes.Waveform(codes.gold(6, k), 25.0) for k in (2, 3, 4, 5)]
    ok = vf >= 0.99
    ok[:margin] = ok[-margin:] = False
    ok[:, :margin] = ok[:, -margin:] = False
    cand = np.argwhere(ok)
    rng.shuffle(cand)
    sites = []
    need = len(KINDS) * len(amps) * sites_per
    for y, x in cand:
        if all((x - s["x"]) ** 2 + (y - s["y"]) ** 2 >= spacing ** 2 for s in sites):
            sites.append(dict(x=int(x), y=int(y)))
        if len(sites) >= need:
            break
    assert len(sites) >= need, f"only {len(sites)} sites fit"
    k = 0
    for kind in KINDS:
        for amp in amps:
            for _ in range(sites_per):
                s = sites[k]
                k += 1
                s.update(kind=kind, amp=amp)
                if kind == "shared4_constellation":
                    ph = float(rng.uniform())
                    s["leds"] = [(dx, dy, codes.Waveform(lib["mseq63_25cps"].chips, 25.0, phase=ph))
                                 for dx, dy in [(-1, -1), (1, -1), (1, 1), (-1, 1)]]
                elif kind == "gold4_constellation":
                    s["leds"] = [(dx, dy, codes.Waveform(g.chips, 25.0, phase=float(rng.uniform())))
                                 for (dx, dy), g in zip([(-1, -1), (1, -1), (1, 1), (-1, 1)], gold)]
                else:
                    w = lib[kind]
                    s["leds"] = [(0, 0, codes.Waveform(w.chips, w.rate, phase=float(rng.uniform())))]
    return sites[:need]
