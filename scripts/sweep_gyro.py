#!/usr/bin/env python3
"""Does starting each point where the gyro predicts it beat starting at its old position?

    python scripts/sweep_gyro.py

Runs the fixed-point tracker on fresh corners in real frame pairs, with 1 to 3 pyramid levels
and 3 to 10 iterations, seeded and unseeded. Writes out/m1/gyro.json and a per-point log,
out/m1/gyro_points.csv.

EuRoC has no true pixel positions, so results are scored against a slow, strong reference:
OpenCV with a 21x21 window, 5 levels and 30 iterations, run both seeded and unseeded. A run
is trusted for a point if tracking back returns within 0.5 pixel and the match lies within
1.5 pixels of the line allowed by the true camera motion. If both runs are trusted but
disagree by more than 1 pixel, the point is not scored. Neither starting method is favoured.
"""
import csv
import json
import sys
from dataclasses import replace
from multiprocessing import Pool
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "scripts")]
import cv2  # noqa: E402
import numpy as np  # noqa: E402

from euroc import Sequence  # noqa: E402
from reference.models import corners, lk_fixed  # noqa: E402
from reference.models.pyramid import build_pyramid  # noqa: E402

SLICES = {"easy": ("V1_01_easy", 100, 700, 4), "fast": ("V1_03_difficult", 900, 1300, 2)}
CFG = lk_fixed.FixedConfig()
CONFIGS = [(lv, it, CFG.max_move) for lv in (1, 2, 3) for it in (3, 5, 10)] + [(3, 10, None)]
ONE = 1 << CFG.pos_f


def strong(a, b, p, guess):
    def go(x, y, s, g):
        return cv2.calcOpticalFlowPyrLK(
            x, y, s.astype(np.float32).reshape(-1, 1, 2), g.astype(np.float32).reshape(-1, 1, 2).copy(),
            winSize=(21, 21), maxLevel=4, flags=cv2.OPTFLOW_USE_INITIAL_FLOW,
            criteria=(cv2.TERM_CRITERIA_COUNT | cv2.TERM_CRITERIA_EPS, 30, 0.005))
    q, st, _ = go(a, b, p, guess)
    q = np.nan_to_num(q.reshape(-1, 2), nan=-1e4, posinf=-1e4, neginf=-1e4)
    back, st2, _ = go(b, a, q, q + (p - guess))
    ok = (st.ravel() > 0) & (st2.ravel() > 0) & (np.linalg.norm(back.reshape(-1, 2) - p, axis=1) < 0.5)
    return q.astype(float), ok


def one_pair(job):
    label, i = job
    cv2.setNumThreads(1)
    seq = SEQ[label]
    a, b = seq.image(i), seq.image(i + 1)
    x, y, _ = corners.best_per_cell(corners.shi_tomasi(a))
    p = np.stack([x, y], 1)[:100].astype(float)
    seed = seq.predict(i, p, BIAS[label])
    seed = np.where(np.isfinite(seed), seed, p)
    ref, good = [], []
    for g in (p, seed):
        q, ok = strong(a, b, p, g)
        ok &= seq.epipolar_error(i, i + 1, p, q) < 1.5
        ok &= ((q > 8) & (q < [743, 471])).all(1)       # still inside the usable image
        ref.append(q)
        good.append(ok)
    clash = good[0] & good[1] & (np.linalg.norm(ref[0] - ref[1], axis=1) > 1)
    truth = np.where(good[0][:, None], ref[0], ref[1])
    use = (good[0] | good[1]) & ~clash
    pa, pb = build_pyramid(a), build_pyramid(b)
    fp, fs = np.rint(p * ONE).astype(np.int64), np.rint(seed * ONE).astype(np.int64)
    m11 = lk_eig(pa[0], fp)
    move = np.linalg.norm(truth - p, axis=1)
    rows = []
    for c, (lv, it, mv) in enumerate(CONFIGS):
        cfg = replace(CFG, levels=lv, iters=it, max_move=mv)
        for s, g in enumerate((fp, fs)):
            q, status, sad, n = lk_fixed.track(pa, pb, fp, cfg, guess=g)
            e = np.linalg.norm(q / ONE - truth, axis=1)
            for k in np.flatnonzero(use):
                rows.append((label, i, k, c, s, status[k], e[k], n[k].sum(),
                             sad[k] / 2 ** cfg.pix_f / cfg.win ** 2, m11[k], move[k],
                             np.linalg.norm(truth[k] - seed[k])))
    return rows, len(p), int(use.sum())


def lk_eig(img, fp):
    """Smaller eigenvalue of the texture matrix per window pixel, (grey/pixel)^2."""
    gx, gy = lk_fixed.gradients(lk_fixed.sample(img, fp, CFG.win + 2, CFG), CFG)
    a, b, c = (gx * gx).sum((1, 2)), (gx * gy).sum((1, 2)), (gy * gy).sum((1, 2))
    return (a + c - np.sqrt((a - c) ** 2 + 4.0 * b * b)) / 2 / CFG.win ** 2 / 4 ** CFG.grad_f


SEQ = {k: Sequence(v[0]) for k, v in SLICES.items()} if (ROOT / "data/euroc").exists() else {}
BIAS = {k: s.still_gyro_bias() for k, s in SEQ.items()}

if __name__ == "__main__":
    for s in SEQ.values():                      # load once, before the workers are forked
        s._truth, s._imu
    jobs = [(k, i) for k, v in SLICES.items() for i in range(v[1], v[2], v[3])]
    with Pool(4) as pool:
        parts = pool.map(one_pair, jobs, chunksize=4)
    rows = [r for part in parts for r in part[0]]
    label = np.array([r[0] for r in rows])
    R = np.array([r[1:] for r in rows], float)
    res = {}
    for name in SLICES:
        n_all = sum(q[1] for q, j in zip(parts, jobs) if j[0] == name)
        n_use = sum(q[2] for q, j in zip(parts, jobs) if j[0] == name)
        print(f"\n{name}: scored {n_use} of {n_all} corners")
        print(f"{'levels iters limit':20}{'':4}{'right%':>8}{'wrong%':>8}{'lost%':>7}{'median px':>10}{'mean iters':>11}"
              "   right% by motion <5, 5-10, 10-20, 20-30, >30 px")
        out = []
        for c, cfg in enumerate(CONFIGS):
            for s in (0, 1):
                r = R[(label == name) & (R[:, 2] == c) & (R[:, 3] == s)]
                ok, e, mv = r[:, 4] == 0, r[:, 5], r[:, 9]
                right = ok & (e < 1)
                bins = [(0, 5), (5, 10), (10, 20), (20, 30), (30, 1e9)]
                by = [float(right[(mv >= lo) & (mv < hi)].mean()) if ((mv >= lo) & (mv < hi)).sum() > 30
                      else None for lo, hi in bins]
                d = dict(levels=cfg[0], iters=cfg[1], max_move=cfg[2], seeded=bool(s), points=len(r),
                         right=right.mean(), wrong=(ok & ~right).mean(), lost=(~ok).mean(),
                         median=np.median(e[right]), mean_iters=r[:, 6].mean(), by_motion=by,
                         start_error_median=float(np.median(r[:, 10] if s else mv)))
                out.append(d)
                print(f"{cfg[0]:6}{cfg[1]:6}{str(cfg[2]):>8}{'gyro' if s else '':>5}{100 * d['right']:7.1f}"
                      f"{100 * d['wrong']:8.1f}{100 * d['lost']:7.1f}{d['median']:10.3f}{d['mean_iters']:11.1f}   "
                      + " ".join("    -" if v is None else f"{100 * v:5.1f}" for v in by))
        print("start error, median px: old position %.2f, gyro %.2f" % (out[0]["start_error_median"],
                                                                      out[1]["start_error_median"]))
        res[name] = dict(corners=n_all, scored=n_use, results=out)
    dst = ROOT / "out/m1"
    dst.mkdir(parents=True, exist_ok=True)
    (dst / "gyro.json").write_text(json.dumps(res, indent=1, default=float))
    with (dst / "gyro_points.csv").open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow("slice frame point levels max_iters max_move seeded status error_px iterations "
                   "mean_abs_diff min_eigenvalue motion_px start_error_px".split())
        for r in rows:
            lv, it, mv = CONFIGS[r[3]]
            w.writerow([r[0], r[1], r[2], lv, it, mv, r[4], lk_fixed.STATUS_NAMES[r[5]],
                        *(round(float(v), 4) for v in (r[6], r[7], r[8], r[9], r[10],
                                                       (r[11] if r[4] else r[10])))])
