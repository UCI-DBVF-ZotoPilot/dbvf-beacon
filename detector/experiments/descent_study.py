"""Full-descent localization study for the compact single-PCB beacon (template v0.2.1).

Question: with the exact 50 x 50 mm layout (device/hardware/beacon_layout_v0.2.json), can the drone
localize itself relative to the beacon all the way from 9 m to touchdown, once the
idealizations of pnp_study.py are removed?

Differences from pnp_study.py (which assumed known LED identity and a perfect world):
  * identity by geometry: all pose LEDs share one code, so the detector sees 5 unlabelled
    blobs; every one of the 5! = 120 assignments is solved (SQPnP) and the one with the
    lowest reprojection error wins. Wrong assignments are counted (misID).
  * camera calibration error: focal length and principal point of the model used by the
    solver differ from the true camera; residual lens distortion adds centroid noise.
  * manufacturing error: LED placement on the board, and height and tilt of the raised
    LED's post (uncalibrated unless --calibrated).
  * beacon not level: the ground under it is sloped (pose is relative to the beacon).
  * far stage: above the pose range the beacon is one blob (the central far emitter);
    lateral position = camera ray through that blob, intersected with the ground at the
    rangefinder height, so it inherits the drone's attitude error and the rangefinder error.
  * exposure control: the drone lowers exposure as it descends so the dots stay below
    ~200 DN (the beacon cannot know the height without a radio link).
  * staged output: per height, which stage is used (far / yaw / pose / blind) and the
    resulting lateral, vertical and yaw errors.

Everything here is MODELLED. Error sizes are stated assumptions (printed), not measurements.
usage: descent_study.py [--trials 300] [--scenario nominal|pessimistic] [--out FILE]
"""
import argparse
from pathlib import Path
import itertools
import json

import cv2
import numpy as np

ap = argparse.ArgumentParser()
ap.add_argument("--trials", type=int, default=300)
ap.add_argument("--scenario", default="nominal", choices=["nominal", "pessimistic"])
# the LED layout lives with the beacon hardware design (device/hardware/)
LAYOUT = Path(__file__).resolve().parents[2] / "device" / "hardware" / "beacon_layout_v0.2.json"
ap.add_argument("--layout-file", default=str(LAYOUT))
ap.add_argument("--heights", default="9,7,5,4,3,2.5,2,1.5,1,0.7,0.5,0.3,0.2,0.15")
ap.add_argument("--calibrated", action="store_true", help="LED positions measured after assembly (photo/caliper)")
ap.add_argument("--use-f", action="store_true", help="also use the far emitter (known identity, time slot) as a 6th pose point")
ap.add_argument("--zero", default="", help="comma list of error keys to set to 0 (ablation)")
ap.add_argument("--out", default=None)
a = ap.parse_args()

S = dict(  # error model, per scenario (1-sigma unless stated)
    nominal=dict(fx_rel=0.003, pp_px=1.0, dist_px=0.05, centroid_extra_px=0.05, att_deg=0.5, rf_rel=0.01, rf_abs=0.02,
                 xy_mm=0.05, post_h_mm=0.3, post_tilt_deg=2.0, slope_deg=5.0, noise_dn=3.0, nframes=5,
                 speed=0.3, exp_s=0.004, tilt_deg=10.0),
    pessimistic=dict(fx_rel=0.01, pp_px=3.0, dist_px=0.15, centroid_extra_px=0.15, att_deg=1.5, rf_rel=0.03, rf_abs=0.05,
                     xy_mm=0.15, post_h_mm=0.5, post_tilt_deg=5.0, slope_deg=10.0, noise_dn=5.0, nframes=3,
                     speed=0.8, exp_s=0.004, tilt_deg=15.0),
)[a.scenario]
if a.calibrated:
    S = dict(S, xy_mm=0.03, post_h_mm=0.1, post_tilt_deg=0.0)
for k in filter(None, a.zero.split(",")):
    S[k] = 0.0 if k != "nframes" else S[k]

rng = np.random.default_rng(1)
FX, W, H = 914.0, 1280, 800
K = np.array([[FX, 0, W / 2], [0, FX, H / 2], [0, 0, 1]])
PIX = 3e-6
FL = FX * PIX
APER = FL / 2.0
FOCUS = 3.0
P_NOM = np.array(json.load(open(a.layout_file))["leds_mm"], float) / 1000.0   # A,B,C,D flat; E raised
N = len(P_NOM)
PERMS = list(itertools.permutations(range(N)))
HANDOFF = dict(yaw_below=3.0, pose_below=1.5)   # template v0.2 handoff (descending)


def rot(roll, pitch, yaw):
    return cv2.Rodrigues(np.array([0.0, 0, yaw]))[0] @ cv2.Rodrigues(np.array([roll, 0, 0]))[0] @ \
        cv2.Rodrigues(np.array([0, pitch, 0]))[0]


def small_rot(sigma_deg):
    """attitude error with sigma_deg per axis (roll, pitch, yaw), the usual way specs are quoted."""
    return cv2.Rodrigues(rng.normal(scale=np.radians(sigma_deg), size=3))[0]


def built_board():
    """true LED positions of one manufactured board (nominal + placement and post errors)."""
    P = P_NOM.copy()
    P[:, :2] += rng.normal(scale=S["xy_mm"] / 1000, size=(N, 2))
    e = 4
    base = P[e].copy()
    base[2] = 0.0
    h = P_NOM[e, 2] + rng.normal(scale=S["post_h_mm"] / 1000)
    tilt = np.radians(abs(rng.normal(scale=S["post_tilt_deg"])))
    az = rng.uniform(0, 2 * np.pi)
    P[e] = base + h * np.array([np.sin(tilt) * np.cos(az), np.sin(tilt) * np.sin(az), np.cos(tilt)])
    return P


def blob_centroid(u, v, sigma, amp, blur_vec, noise):
    rad = int(np.ceil(3 * sigma + np.abs(blur_vec).max() + 3))
    x0, y0 = int(round(u)) - rad, int(round(v)) - rad
    yy, xx = np.mgrid[y0:y0 + 2 * rad + 1, x0:x0 + 2 * rad + 1].astype(np.float64)
    img = np.zeros_like(xx)
    for t in np.linspace(-0.5, 0.5, 9):
        img += np.exp(-((xx - u - t * blur_vec[0]) ** 2 + (yy - v - t * blur_vec[1]) ** 2) / (2 * sigma ** 2))
    img = np.minimum(img * amp / 9 + 20, 255) - 20 + rng.normal(scale=noise, size=img.shape)
    thr = max(img.max() * 0.3, 4 * noise)
    m = img > thr
    if m.sum() == 0:
        return None
    w = (img - thr) * m
    return np.array([(w * xx).sum() / w.sum(), (w * yy).sum() / w.sum()]), np.sqrt(m.sum() / np.pi)


def solve_unlabelled(Pm, meas, Kest):
    """try every LED assignment; return (rvec, tvec, perm, rms) of the best fit."""
    best = None
    for perm in PERMS:
        img = meas[list(perm)]
        ok, rv, tv = cv2.solvePnP(Pm, img.reshape(-1, 1, 2), Kest, None, flags=cv2.SOLVEPNP_SQPNP)
        if not ok:
            continue
        pr, _ = cv2.projectPoints(Pm, rv, tv, Kest, None)
        rms = float(np.sqrt(np.mean(np.sum((pr.reshape(-1, 2) - img) ** 2, 1))))
        if best is None or rms < best[3]:
            best = (rv, tv, perm, rms)
    return best


def trial(h):
    P_true = built_board()
    slope = rot(np.radians(rng.normal(scale=S["slope_deg"] / 1.4)), np.radians(rng.normal(scale=S["slope_deg"] / 1.4)), 0)
    # beacon frame -> world: beacon lies on a slope; drone height h is above the beacon centre
    roll, pitch = np.radians(rng.uniform(-S["tilt_deg"], S["tilt_deg"], 2))
    yaw = rng.uniform(0, 2 * np.pi)
    half_w, half_h = h * (W / 2 - 60) / FX, h * (H / 2 - 60) / FX
    off = np.array([rng.uniform(-1, 1) * max(half_w - 0.05, 0) * 0.7, rng.uniform(-1, 1) * max(half_h - 0.05, 0) * 0.7])
    C_w = np.array([off[0], off[1], h])
    R_cw = rot(np.pi + roll, pitch, yaw).T                       # world -> camera
    # beacon-frame quantities (truth): camera centre and rotation relative to the beacon
    R_cb = R_cw @ slope                                          # beacon -> camera
    C_b = slope.T @ C_w
    t_cb = -R_cb @ C_b
    Kest = K.copy()
    Kest[0, 0] = Kest[1, 1] = FX * (1 + rng.normal(scale=S["fx_rel"]))
    Kest[0, 2] += rng.normal(scale=S["pp_px"])
    Kest[1, 2] += rng.normal(scale=S["pp_px"])
    vel = rng.normal(size=2)
    blur = vel / np.linalg.norm(vel) * S["speed"] * S["exp_s"] * FX / h
    defocus = APER * FL * abs(1 / h - 1 / FOCUS) / PIX
    sigma = np.hypot(0.8, defocus / 2.5)
    noise = S["noise_dn"] / np.sqrt(S["nframes"])
    out = dict()

    # ---- far stage: the LED cluster seen as one blob (no separate far emitter); its centroid
    # is the mean of the five LEDs (a few mm off the board centre; that offset counts as error)
    uvs, _ = cv2.projectPoints(P_true, cv2.Rodrigues(R_cb)[0], t_cb, K, None)
    uvF = uvs.reshape(-1, 2).mean(0)
    if 0 <= uvF[0] < W and 0 <= uvF[1] < H:
        c = blob_centroid(uvF[0], uvF[1], sigma, 200.0, blur, noise)
        if c is not None:
            uv = c[0] + rng.normal(scale=np.hypot(S["dist_px"], S["centroid_extra_px"]), size=2)
            ray_c = np.linalg.inv(Kest) @ np.array([uv[0], uv[1], 1.0])
            R_est = small_rot(S["att_deg"]) @ R_cw            # drone's attitude estimate (world -> camera)
            ray_w = R_est.T @ ray_c
            # rangefinder along the camera axis hits the sloped ground under the drone, not the
            # beacon; the drone converts slant range to height with its attitude estimate
            n_g = slope @ np.array([0.0, 0, 1])
            d_true = R_cw.T @ np.array([0.0, 0, 1])
            r_true = -(n_g @ C_w) / (n_g @ d_true)
            r_meas = r_true * (1 + rng.normal(scale=S["rf_rel"])) + rng.normal(scale=S["rf_abs"])
            h_rf = r_meas * -(R_est.T @ np.array([0.0, 0, 1]))[2]
            s = h_rf / -ray_w[2]
            beacon_rel = s * ray_w                             # beacon position relative to camera (world)
            est_C = -beacon_rel                                # camera relative to beacon (world, ground level)
            true_C = C_w
            out["far_lat"] = float(np.hypot(*(est_C[:2] - true_C[:2])))
            out["far_vert"] = float(abs(h_rf - h))

    # ---- pose stage: 5 unlabelled dots
    uv, _ = cv2.projectPoints(P_true, cv2.Rodrigues(R_cb)[0], t_cb, K, None)
    uv = uv.reshape(-1, 2)
    depth = (R_cb @ P_true.T + t_cb[:, None])[2]
    if (uv[:, 0] < 5).any() or (uv[:, 0] > W - 5).any() or (uv[:, 1] < 5).any() or (uv[:, 1] > H - 5).any() \
            or (depth <= 0).any():
        out["pose"] = "out_of_view"
        return out
    meas, sizes = [], []
    for u, v in uv:
        c = blob_centroid(u, v, sigma, 200.0, blur, noise)   # exposure control keeps peaks ~200 DN
        if c is None:
            out["pose"] = "not_detected"
            return out
        meas.append(c[0])
        sizes.append(c[1])
    meas = np.array(meas) + rng.normal(scale=np.hypot(S["dist_px"], S["centroid_extra_px"]), size=(N, 2))
    dmin = min(np.linalg.norm(uv[i] - uv[j]) for i in range(N) for j in range(i + 1, N))
    if dmin < 2.2 * (max(sizes) + 1):
        out["pose"] = "merged"
        return out
    order = rng.permutation(N)                                 # detector does not know which blob is which
    shuffled = meas[order]
    Pm = P_NOM.copy()                                          # solver uses the nominal (design) layout
    if a.calibrated:
        Pm = P_true + rng.normal(scale=0.03e-3, size=P_true.shape)
    best = solve_unlabelled(Pm, shuffled, Kest)
    if best is None:
        out["pose"] = "pnp_failed"
        return out
    rv, tv, perm, rms = best
    # gravity-aided PnP: tilt from the drone's IMU, heading from the PnP solution, then the
    # translation is linear given the rotation (beacon assumed level; its slope is an error)
    Re0 = cv2.Rodrigues(rv)[0]
    R_imu = small_rot(S["att_deg"]) @ R_cw
    M = R_imu.T @ Re0
    psi = np.arctan2(M[1, 0] - M[0, 1], M[0, 0] + M[1, 1])
    Rz = cv2.Rodrigues(np.array([0.0, 0, psi]))[0]
    Rg = R_imu @ Rz
    img = shuffled[list(perm)]
    A, b = [], []
    for Pi, (u, v) in zip(Pm, img):
        x = np.linalg.inv(Kest) @ np.array([u, v, 1.0])
        X = np.array([[0, -x[2], x[1]], [x[2], 0, -x[0]], [-x[1], x[0], 0]])
        A.append(X)
        b.append(-X @ Rg @ Pi)
    tg = np.linalg.lstsq(np.vstack(A), np.concatenate(b), rcond=None)[0]
    Cg = Rz @ (-Rg.T @ tg)                                     # camera relative to beacon, world axes
    out.update(g_lat=float(np.hypot(*(Cg[:2] - C_w[:2]))), g_yaw=float(abs(np.degrees(psi))))
    true_perm = tuple(int(np.where(order == k)[0][0]) for k in range(N))
    Re = cv2.Rodrigues(rv)[0]
    Ce = (-Re.T @ tv).ravel()
    xt, xe = R_cb.T[:, 0], Re.T[:, 0]
    Cw_un = R_imu.T @ Re @ Ce                                  # unaided PnP converted to world axes with the IMU
    out.update(pose="ok", lat=float(np.hypot(*(Ce - C_b)[:2])), vert=float(abs((Ce - C_b)[2])),
               lat_w=float(np.hypot(*(Cw_un[:2] - C_w[:2]))),
               yaw=float(abs(np.degrees(np.arctan2(xt[0] * xe[1] - xt[1] * xe[0], xt[0] * xe[0] + xt[1] * xe[1])))),
               misid=bool(tuple(perm) != true_perm), rms=rms, dmin_px=float(dmin))
    return out


def q(x, p):
    return float(np.percentile(x, p)) if len(x) else float("nan")


heights = [float(v) for v in a.heights.split(",")]
print(f"scenario {a.scenario}{' (calibrated board)' if a.calibrated else ''}: " + ", ".join(f"{k}={v}" for k, v in S.items()))
print("layout", a.layout_file, f"({N} pose LEDs, identity by geometry: best of {len(PERMS)} assignments)")
print(f"\n{'h':>5s} | {'far stage: lateral cm med [p95]':>32s} | {'pose stage: lat cm med [p95]  vert cm  yaw deg med [p95]  misID%  gross%  avail%':>78s} | {'g-PnP lat cm':>15s} | stage used -> lateral med [p95] / yaw med [p95]")
res = {}
for h in heights:
    rs = [trial(h) for _ in range(a.trials)]
    far = np.array([r["far_lat"] for r in rs if "far_lat" in r]) * 100
    okr = [r for r in rs if r.get("pose") == "ok"]
    avail = len(okr) / len(rs)
    lat = np.array([r["lat"] for r in okr]) * 100
    ver = np.array([r["vert"] for r in okr]) * 100
    yaw = np.array([r["yaw"] for r in okr])
    mis = np.mean([r["misid"] for r in okr]) if okr else float("nan")
    gross = np.mean((lat > 5) | (yaw > 3)) if okr else float("nan")
    glat = np.array([r["g_lat"] for r in okr]) * 100
    latw = np.array([r["lat_w"] for r in okr]) * 100
    gyaw = np.array([r["g_yaw"] for r in okr])
    stage = "pose" if h < HANDOFF["pose_below"] else ("yaw" if h < HANDOFF["yaw_below"] else "far")
    if stage != "far" and avail < 0.5:
        stage = "blind" if h < 0.5 else "far"
    used_lat = q(glat, 50) if stage == "pose" else q(far, 50)
    used_lat95 = q(glat, 95) if stage == "pose" else q(far, 95)
    # yaw relative to the beacon (what aligns the drone with the payload) comes from the
    # unaided PnP; the gravity-aided heading also absorbs the beacon's slope
    used_yaw = q(yaw, 50) if stage in ("pose", "yaw") else float("nan")
    used_yaw95 = q(yaw, 95) if stage in ("pose", "yaw") else float("nan")
    reasons = {}
    for r in rs:
        reasons[r.get("pose", "?")] = reasons.get(r.get("pose", "?"), 0) + 1
    res[str(h)] = dict(far_med=q(far, 50), far_p95=q(far, 95), pose_avail=avail, lat_med=q(lat, 50), lat_p95=q(lat, 95),
                       vert_med=q(ver, 50), yaw_med=q(yaw, 50), yaw_p95=q(yaw, 95), misid=float(mis), gross=float(gross),
                       stage=stage, reasons=reasons, glat_med=q(glat, 50), glat_p95=q(glat, 95),
                       latw_med=q(latw, 50), latw_p95=q(latw, 95), gyaw_med=q(gyaw, 50), gyaw_p95=q(gyaw, 95), used_lat=used_lat, used_lat95=used_lat95,
                       used_yaw=used_yaw, used_yaw95=used_yaw95)
    pose_s = (f"{q(lat,50):6.2f} [{q(lat,95):6.2f}]   {q(ver,50):5.2f}   {q(yaw,50):5.2f} [{q(yaw,95):5.2f}]   "
              f"{100*mis:5.1f}   {100*gross:5.1f}   {100*avail:5.0f}") if len(okr) >= 10 else \
        f"n/a: " + ", ".join(f"{k} {100*v/len(rs):.0f}%" for k, v in reasons.items())
    gs = f"{q(glat,50):5.2f} [{q(glat,95):5.2f}]" if len(okr) >= 10 else "n/a"
    print(f"{h:5.2f} | {q(far,50):14.2f} [{q(far,95):7.2f}]        | {pose_s:>78s} | {gs:>15s} | {stage:5s} -> "
          f"{used_lat:.2f} [{used_lat95:.2f}] cm / " + (f"{used_yaw:.2f} [{used_yaw95:.2f}] deg" if used_yaw == used_yaw else "-"))
if a.out:
    json.dump(dict(scenario=a.scenario, calibrated=a.calibrated, settings=S, results=res), open(a.out, "w"), indent=1)
