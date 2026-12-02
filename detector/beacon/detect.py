"""Find a blinking beacon in a video clip.

    python -m beacon.detect CLIP [--mode sq1] [--mode mseq63] [--start S] [--duration S] [--out result.json]

Steps per frame: register to the middle frame (register.py), high-pass, remove the frame-wide mean,
fold into each waveform's phase bins (fold.py). Then score every pixel against each waveform and
its decoys. Prints the top candidates per waveform; a candidate is credible when its score beats
the best decoy score ("margin" > 0).
"""
from __future__ import annotations

import argparse
import json
import time

import numpy as np

from . import codes, video
from .fold import DECOY_FACTORS, Folder, decoy_codes, high_pass, peaks, robust_standardize
from .register import Registration


def detect(path, modes=("sq1",), start=0.0, duration=None, top=10, sigma=4.0, min_coverage=0.5, log=print):
    """Run the detector on `path`. Returns a dict with clip info and, per mode, the candidates."""
    t0 = time.time()
    t_all = video.timestamps(path)
    i0 = int(np.searchsorted(t_all, start))
    i1 = len(t_all) if duration is None else int(np.searchsorted(t_all, start + duration))
    t = t_all[i0:i1] - t_all[i0]
    log(f"{path}: {len(t_all)} frames at {video.frame_rate(t_all):.3f} fps; using {i1 - i0} frames; "
        f"timing gaps: {video.gaps(t_all) or 'none'}")

    mid = (i0 + i1) // 2
    ref = next(g for _, g in video.gray_frames(path, mid, mid + 1))
    reg = Registration(ref)
    shape = ref.shape
    waves = {m: codes.firmware(m) for m in modes}
    # per mode: the target's folder first; square waves also fold their rate decoys (fold.py)
    folders = {m: [Folder(w, shape)] + ([Folder(w.scaled(f), shape) for f in DECOY_FACTORS] if len(w.chips) == 2 else [])
               for m, w in waves.items()}
    sum_sq = np.zeros(shape, np.float32)
    coverage = np.zeros(shape, np.int32)
    last_H, n_used, n_fallback = None, 0, 0

    for k, (_, gray) in enumerate(video.gray_frames(path, i0, i1)):
        Hm = reg.homography(gray)
        if Hm is None:                       # unreliable match: reuse the last good homography
            Hm, n_fallback = last_H, n_fallback + 1
            if Hm is None:
                continue
        last_H = Hm
        img, valid = reg.warp(gray, Hm)
        x = high_pass(img, valid, sigma)
        x[valid] -= x[valid].mean()          # frame-wide pulses (exposure, codec keyframes) cancel
        sum_sq += x * x
        coverage += valid
        for group in folders.values():
            for f in group:
                f.add(t[k], x)
        n_used += 1
    log(f"registered and folded {n_used} frames in {time.time() - t0:.0f} s ({n_fallback} reused a homography)")

    valid = coverage >= min_coverage * n_used
    result = dict(clip=str(path), frames=n_used, fps=video.frame_rate(t_all), gaps=video.gaps(t_all), modes={})
    for m, group in folders.items():
        target = group[0]
        if len(group) > 1:                                   # square wave: decoys at other rates
            scored = [f.score(sum_sq, n_used) for f in group]
        else:                                                # code: random codes on the same fold
            scored = [target.score(sum_sq, n_used)] + [target.score(sum_sq, n_used, c)
                                                       for c in decoy_codes(len(target.wave.chips))]
        maps = [robust_standardize(z, valid) for z, _ in scored]
        shifts = [s for _, s in scored]
        decoy_max = float(max(z[valid].max() for z in maps[1:]))
        cands = [dict(x=x, y=y, score=round(v, 2), margin=round(v - decoy_max, 2),
                      first_on_s=round(float(shifts[0][y, x]) * target.wave.period / target.bins, 3))
                 for x, y, v in peaks(maps[0], top)]
        result["modes"][m] = dict(waveform=target.wave.name, decoy_max=round(decoy_max, 2), candidates=cands)
    return result


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("clip")
    ap.add_argument("--mode", action="append", help="firmware mode: sq1, sq12, mseq63, manch31, gold (repeatable)")
    ap.add_argument("--start", type=float, default=0.0, help="start time (s)")
    ap.add_argument("--duration", type=float, default=None, help="seconds to use (default: to the end)")
    ap.add_argument("--top", type=int, default=10)
    ap.add_argument("--out", default=None, help="write the result as JSON")
    a = ap.parse_args()
    r = detect(a.clip, a.mode or ["sq1"], a.start, a.duration, a.top)
    for m, d in r["modes"].items():
        print(f"\n{m} ({d['waveform']}): best decoy {d['decoy_max']:.2f}")
        for c in d["candidates"]:
            flag = "  <- beats every decoy" if c["margin"] > 0 else ""
            print(f"  ({c['x']:4d}, {c['y']:4d})  score {c['score']:6.2f}  margin {c['margin']:+6.2f}  "
                  f"first on {c['first_on_s']:.3f} s{flag}")
    if a.out:
        with open(a.out, "w") as fh:
            json.dump(r, fh, indent=1)


if __name__ == "__main__":
    main()
