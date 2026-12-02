"""Validate frame timing of a ProtoCam MP4 from container timestamps (no decode)."""
import sys
from collections import Counter
from fractions import Fraction

import av

path = sys.argv[1]
c = av.open(path)
s = c.streams.video[0]
print("codec:", s.codec_context.name, s.codec_context.width, "x", s.codec_context.height)
print("time_base:", s.time_base, "avg_rate:", s.average_rate, "base_rate:", s.base_rate,
      "guessed:", s.guessed_rate, "declared frames:", s.frames)
print("container duration (s):", c.duration / 1e6 if c.duration else None)
for k, v in (c.metadata or {}).items():
    print("  meta", k, "=", v)
for k, v in (s.metadata or {}).items():
    print("  stream meta", k, "=", v)

pts = []
for pkt in c.demux(s):
    if pkt.pts is None:
        continue
    pts.append(pkt.pts)
pts.sort()  # presentation order
tb = s.time_base
t_us = [float(p * tb) * 1e6 for p in pts]
n = len(t_us)
d = [t_us[i + 1] - t_us[i] for i in range(n - 1)]
span = (t_us[-1] - t_us[0]) / 1e6
print(f"\npackets with pts: {n}")
print(f"first pts {t_us[0]/1e6:.6f}s last {t_us[-1]/1e6:.6f}s span {span:.6f}s")
print(f"mean fps over span: {(n-1)/span:.4f}")
ds = sorted(d)
print(f"delta us: min {ds[0]:.1f} p1 {ds[len(ds)//100]:.1f} median {ds[len(ds)//2]:.1f} "
      f"p99 {ds[len(ds)*99//100]:.1f} max {ds[-1]:.1f}")
hist = Counter(round(x / 100) * 100 for x in d)  # 0.1 ms buckets
print("delta histogram (0.1 ms buckets, us -> count):")
for k in sorted(hist):
    print(f"  {k:7d}: {hist[k]}")
# gaps that look like dropped frames (> 1.5 nominal intervals)
gaps = [(i, x) for i, x in enumerate(d) if x > 15000]
print(f"\ngaps > 15 ms: {len(gaps)}")
for i, x in gaps[:30]:
    print(f"  after frame {i}: {x/1000:.3f} ms  (~{x/10000 - 1:.2f} missing)")
missing = sum(round(x / 10000) - 1 for _, x in gaps)
print(f"estimated missing frames: {missing}; expected frames at 100fps over span: {span*100+1:.1f}")
short = [(i, x) for i, x in enumerate(d) if x < 5000]
print(f"deltas < 5 ms (duplicates/bunching): {len(short)}")
