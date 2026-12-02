"""Close-range localization study: how accurately can the drone camera's pose relative to
an LED constellation be recovered, vs height, LED spacing and layout?

Monte Carlo, per trial:
  - camera: OV9281 pinhole (fx = fy = 914 px, 1280x800), looking down at height h with
    random roll/pitch (+/- tilt_deg), random yaw, random lateral offset (pad kept in view
    when possible)
  - constellation: N LEDs on a plane (layouts below), spacing s
  - image formation of each LED on a small patch: Gaussian PSF (optics) + defocus blur
    from a thin-lens model focused at `focus_m`, linear motion blur, brightness falling
    as 1/h^2 from a reference level at 9 m, clipped at 255 (saturation/bloom unless
    `autodim`), Gaussian noise; averaged over `nframes` ON frames (the code tells which)
  - measurement: threshold + intensity-weighted centroid per LED (identity known from
    its code); blobs closer than their size are flagged as merged
  - pose: cv2.solvePnP (IPPE for planar layouts); error of the camera position relative
    to the pad (lateral and vertical) and of the attitude; gross failures counted
  Reference: the far-range single-blob estimate (pad centre from one blob + the drone's
  own attitude with error att_err_deg), to show where the constellation starts to win.

usage: pnp_study.py [--trials 300] [--focus 3.0] [--autodim] [--out FILE]
"""
import argparse
import json

import cv2
import numpy as np

from beacon.camera import FX, H, K, W, blur_sigma, centroid, render_blob, rot, saturate

ap = argparse.ArgumentParser()
ap.add_argument("--trials", type=int, default=300)
ap.add_argument("--focus", type=float, default=3.0, help="lens focus distance (m)")
ap.add_argument("--fnum", type=float, default=2.0)
ap.add_argument("--amp9", type=float, default=40.0, help="LED peak above background at 9 m (DN)")
ap.add_argument("--noise", type=float, default=3.0, help="per-pixel noise (DN)")
ap.add_argument("--nframes", type=int, default=10, help="ON frames averaged per measurement")
ap.add_argument("--speed", type=float, default=0.3, help="lateral speed during exposure (m/s)")
ap.add_argument("--exp", type=float, default=0.004, help="exposure (s)")
ap.add_argument("--tilt", type=float, default=10.0, help="max roll/pitch (deg)")
ap.add_argument("--att-err", type=float, default=1.0, help="drone attitude error for the single-blob reference (deg)")
ap.add_argument("--autodim", action="store_true", help="beacon dims so the peak stays <= 200 DN")
ap.add_argument("--raise-frac", type=float, default=0.4, help="raised LED height as a fraction of the span")
ap.add_argument("--layout-file", default=None, help="JSON with leds_mm: [[x,y,z],...] for --layouts custom")
ap.add_argument("--imu", action="store_true", help="resolve the planar PnP ambiguity with the drone's gravity estimate")
ap.add_argument("--layouts", default="square4,kite4,pent5")
ap.add_argument("--heights", default="0.5,1,2,3,5,9")
ap.add_argument("--spacings", default="0.05,0.1,0.2,0.3")
ap.add_argument("--out", default=None)
a = ap.parse_args()
rng = np.random.default_rng(0)


def layout(name, s):
    if name == "custom":                       # exact layout from --layout-file (mm), s ignored
        import json as _json
        return np.array(_json.load(open(a.layout_file))["leds_mm"], float) / 1000.0
    if name == "square4":                      # symmetric: identity must come from codes
        p = np.array([[-1, -1], [1, -1], [1, 1], [-1, 1]]) * s / 2
    elif name == "kite4":                      # asymmetric 4-point
        p = np.array([[0, -0.6], [0.5, 0], [0, 0.4], [-0.35, 0.05]]) * s
    elif name in ("pent5", "pent5_raised"):    # 4 corners + off-centre 5th
        p = np.array([[-1, -1], [1, -1], [1, 1], [-1, 1], [0.35, 0.2]]) * s / 2
    z = np.zeros(len(p))
    if name == "pent5_raised":                 # 5th LED raised off the plane: breaks the flip
        z[4] = a.raise_frac * s
    return np.column_stack([p, z])


def trial(h, s, lay):
    P = layout(lay, s)
    roll, pitch = np.radians(rng.uniform(-a.tilt, a.tilt, 2))
    yaw = rng.uniform(0, 2 * np.pi)
    # camera above the pad at height h with lateral offset so the pad stays in view
    half_w = h * (W / 2 - 60) / FX
    half_h = h * (H / 2 - 60) / FX
    off = np.array([rng.uniform(-1, 1) * max(half_w - s, 0) * 0.7, rng.uniform(-1, 1) * max(half_h - s, 0) * 0.7])
    Rwc = rot(np.pi + roll, pitch, yaw)          # camera looks down (z_cam towards ground)
    C = np.array([off[0], off[1], h])           # camera centre in pad coords
    R = Rwc.T
    t = -R @ C
    uv, _ = cv2.projectPoints(P, cv2.Rodrigues(R)[0], t, K, None)
    uv = uv.reshape(-1, 2)
    depth = (R @ P.T + t[:, None])[2]
    if (uv[:, 0] < 5).any() or (uv[:, 0] > W - 5).any() or (uv[:, 1] < 5).any() or (uv[:, 1] > H - 5).any() or (depth <= 0).any():
        return dict(status="out_of_view")
    # optics
    sigma = blur_sigma(h, a.focus, a.fnum)                           # optics + defocus (px)
    amp = a.amp9 * (9.0 / h) ** 2
    if a.autodim:
        amp = min(amp, 200.0)
    vel = rng.normal(size=2)
    vel = vel / np.linalg.norm(vel) * a.speed
    blur = vel * a.exp * FX / h                                       # px
    meas = []
    sizes = []
    for (u, v) in uv:
        img, x0, y0 = render_blob(u, v, sigma, amp, blur)
        img = saturate(img)                                           # clip at 255 over a 20 DN background
        img = img + rng.normal(scale=a.noise / np.sqrt(a.nframes), size=img.shape)
        c = centroid(img, x0, y0, a.noise / np.sqrt(a.nframes))
        if c is None:
            return dict(status="not_detected")
        meas.append(c[:2])
        sizes.append(np.sqrt(c[2] / np.pi))
    meas = np.array(meas)
    dmin = min(np.linalg.norm(uv[i] - uv[j]) for i in range(len(uv)) for j in range(i + 1, len(uv)))
    merged = dmin < 2.2 * (max(sizes) + 1)
    planar = bool(np.allclose(P[:, 2], 0))
    flag = cv2.SOLVEPNP_IPPE if planar else cv2.SOLVEPNP_SQPNP
    if a.imu and planar:
        # both planar solutions; keep the one whose tilt agrees with the drone's gravity
        # estimate (true camera axis perturbed by att_err_deg)
        n, rvs, tvs, _ = cv2.solvePnPGeneric(P, meas.reshape(-1, 1, 2), K, None, flags=cv2.SOLVEPNP_IPPE)
        if n == 0:
            return dict(status="pnp_failed")
        g_true = R @ np.array([0, 0, -1.0])
        pert = cv2.Rodrigues(rng.normal(size=3) / np.sqrt(3) * np.radians(a.att_err))[0]
        g_imu = pert @ g_true
        best = min(range(n), key=lambda k: np.linalg.norm(cv2.Rodrigues(rvs[k])[0] @ np.array([0, 0, -1.0]) - g_imu))
        rv, tv = rvs[best], tvs[best]
    else:
        ok, rv, tv = cv2.solvePnP(P, meas.reshape(-1, 1, 2), K, None, flags=flag)
        if not ok:
            return dict(status="pnp_failed")
    Re = cv2.Rodrigues(rv)[0]
    Ce = (-Re.T @ tv).ravel()
    pos_err = Ce - C
    dR = Re @ R.T
    att_err = np.degrees(np.arccos(np.clip((np.trace(dR) - 1) / 2, -1, 1)))
    # yaw = heading about the pad's vertical axis: camera x-axis expressed in pad coordinates,
    # projected onto the pad plane, true vs estimated
    xt, xe = R.T[:, 0], Re.T[:, 0]
    yaw_err = abs(np.degrees(np.arctan2(xt[0] * xe[1] - xt[1] * xe[0], xt[0] * xe[0] + xt[1] * xe[1])))
    # single-blob reference: pad centre seen as one blob; lateral position from the
    # drone's attitude estimate, which is off by att_err_deg in a random direction
    lat_ref = h * np.tan(np.radians(a.att_err))
    return dict(status="ok", lat=float(np.hypot(*pos_err[:2])), vert=float(abs(pos_err[2])), att=float(att_err),
                yaw=float(yaw_err),
                merged=bool(merged), dmin_px=float(dmin), sigma=float(sigma), sat=bool(amp + 20 > 255),
                lat_ref=float(lat_ref))


heights = [float(v) for v in a.heights.split(",")]
spacings = [float(v) for v in a.spacings.split(",")]
layouts = a.layouts.split(",")
res = {}
print(f"settings: focus {a.focus} m, f/{a.fnum}, LED {a.amp9} DN at 9 m ({'auto-dimmed' if a.autodim else 'fixed, saturates up close'}), "
      f"noise {a.noise} DN, {a.nframes} frames averaged, speed {a.speed} m/s, exposure {a.exp*1e3:.0f} ms, tilt +/-{a.tilt} deg")
print(f"single-blob reference: lateral error from a {a.att_err} deg attitude error = h x tan(err): "
      + ", ".join(f"{h} m: {100*h*np.tan(np.radians(a.att_err)):.1f} cm" for h in heights))
for lay in layouts:
    print(f"\nlayout {lay}: median [95th pct] lateral / vertical error (cm), attitude (deg); % gross (>5 cm or >3 deg); % merged; % out of view")
    print(f"  {'h (m)':>6s} " + " ".join(f"{'s=' + str(int(s*100)) + ' cm':>30s}" for s in spacings))
    for h in heights:
        cells = []
        for s in spacings:
            rs = [trial(h, s, lay) for _ in range(a.trials)]
            okr = [r for r in rs if r["status"] == "ok"]
            oov = sum(r["status"] == "out_of_view" for r in rs) / len(rs)
            if len(okr) < 10:
                cells.append(f"{'n/a (oov ' + str(int(100*oov)) + '%)':>30s}")
                res[f"{lay}/{h}/{s}"] = dict(n_ok=len(okr), oov=oov)
                continue
            lat = np.array([r["lat"] for r in okr]) * 100
            ver = np.array([r["vert"] for r in okr]) * 100
            att = np.array([r["att"] for r in okr])
            yaw = np.array([r["yaw"] for r in okr])
            gross = np.mean((lat > 5) | (att > 3))
            merged = np.mean([r["merged"] for r in okr])
            res[f"{lay}/{h}/{s}"] = dict(lat_med=float(np.median(lat)), lat_p95=float(np.percentile(lat, 95)),
                                         yaw_med=float(np.median(yaw)), yaw_p95=float(np.percentile(yaw, 95)),
                                         vert_med=float(np.median(ver)), att_med=float(np.median(att)),
                                         gross=float(gross), merged=float(merged), oov=float(oov),
                                         dmin_px_med=float(np.median([r["dmin_px"] for r in okr])),
                                         sat=float(np.mean([r["sat"] for r in okr])))
            cells.append(f"{np.median(lat):5.2f}[{np.percentile(lat,95):5.1f}]/{np.median(ver):4.1f} y{np.median(yaw):4.2f}[{np.percentile(yaw,95):4.1f}]d "
                         f"g{100*gross:3.0f} m{100*merged:3.0f} o{100*oov:2.0f}")
        print(f"  {h:6.1f} " + " ".join(f"{c:>30s}" for c in cells))
if a.out:
    json.dump(dict(settings=vars(a), results=res), open(a.out, "w"), indent=1)
