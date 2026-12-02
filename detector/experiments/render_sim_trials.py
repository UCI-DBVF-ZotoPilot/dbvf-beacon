"""Render tracked videos of the injected (mock) beacons from a code_study.py arm.

Reconstructs the exact injected sites/codes/phases (pipeline/sim_sites.py, same seed and
amplitudes as the study), then for each waveform renders (a) the faintest beacon that was
still ranked #1 in the whole frame and (b) the brightest one, with pipeline/render_track.py
on the re-encoded injected clip. Videos go to media/sim/code_study_<arm>/ and are listed in
media/INDEX.md.

usage: render_sim_trials.py ARM INJECTED_CLIP STREAM_OUT RESULTS_JSON --amps 1,2,4,8
                            [--seed 3] [--sites 5] [--start 20] [--dur 10]
"""
import argparse
import json
import subprocess
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pipeline"))
import sim_sites  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("arm")
ap.add_argument("clip")
ap.add_argument("sout")
ap.add_argument("results")
ap.add_argument("--amps", required=True)
ap.add_argument("--seed", type=int, default=3)
ap.add_argument("--sites", type=int, default=5)
ap.add_argument("--start", type=float, default=20.0)
ap.add_argument("--dur", type=float, default=10.0)
ap.add_argument("--faintest-only", action="store_true", help="render only the faintest rank-1 beacon per waveform")
ap.add_argument("--suffix", default="", help="added to file names (e.g. _40s)")
a = ap.parse_args()
vf = np.load(Path(a.sout) / "vfrac.npy").astype(np.float32)
sites = sim_sites.build_sites(vf, [float(v) for v in a.amps.split(",")], a.sites, a.seed)
rows = json.load(open(a.results))["rows"]
assert all((s["x"], s["y"], s["kind"]) == (r["x"], r["y"], r["kind"]) for s, r in zip(sites, rows))
outdir = ROOT / "media" / "sim" / f"code_study_{a.arm}"
outdir.mkdir(parents=True, exist_ok=True)
NAMES = {"square_1Hz": "square 1 Hz", "square_12.3Hz": "square 12.3 Hz", "mseq63_25cps": "m-seq 63 @25/s",
         "manch_mseq31_25cps": "Manchester m-seq 31 @25/s", "gold4_constellation": "4 LEDs, 4 Gold codes",
         "shared4_constellation": "4 LEDs, shared code"}
index_lines = []
for kind in sim_sites.KINDS:
    idx = [i for i, s in enumerate(sites) if s["kind"] == kind]
    found = [i for i in idx if rows[i]["rank"] == 1]
    picks = []
    if found:
        picks.append(("faintest_rank1", min(found, key=lambda i: (rows[i]["amp"], -rows[i]["z"]))))
    if not a.faintest_only:
        picks.append(("brightest", max(idx, key=lambda i: (rows[i]["amp"], rows[i]["z"]))))
    done = set()
    for tag, i in picks:
        if i in done:
            continue
        done.add(i)
        s, r = sites[i], rows[i]
        ws = [w for _, _, w in s["leds"]]
        chips = ",".join("".join(str(int(c)) for c in w.chips) for w in ws)
        phases = ",".join(f"{w.phase:.6f}" for w in ws)
        name = f"{kind}_{r['amp']:g}DN_{tag}{a.suffix}.mp4"
        label = f"SIM {a.arm} | {NAMES[kind]} | {r['amp']:g} DN | z {r['z']:.1f} rank {r['rank']}"
        cmd = [sys.executable, "-I", str(ROOT / "pipeline" / "render_track.py"), a.clip, a.sout, str(s["x"]), str(s["y"]),
               "1.0", "0.0", "--chips", chips, "--chip-rate", f"{ws[0].rate:.6f}", "--phases", phases,
               "--start", str(a.start), "--dur", str(a.dur), "--label", label, "--out", str(outdir / name)]
        p = subprocess.run(cmd, capture_output=True, text=True)
        print(("ok   " if p.returncode == 0 else "FAIL ") + name + ("" if p.returncode == 0 else "\n" + p.stderr[-800:]), flush=True)
        if p.returncode == 0:
            index_lines.append(f"| `sim/code_study_{a.arm}/{name}` | {NAMES[kind]}, {r['amp']:g} DN injected "
                               f"({tag.replace('_', ' ')}, {a.dur:g} s segment) | {a.arm} | z {r['z']:.1f}, whole-frame rank {r['rank']} |")
idx_path = ROOT / "media" / "INDEX.md"
with open(idx_path, "a", encoding="utf-8") as fh:
    fh.write("\n".join(index_lines) + "\n")
print("index updated:", idx_path)
