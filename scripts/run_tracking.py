#!/usr/bin/env python3
"""Run the full tracker (find corners, track, refill) on real EuRoC video.

    python scripts/run_tracking.py

Compares the fixed-point model, the floating-point model and OpenCV. Writes
out/m1/tracking.json, and out/m1/tracks_<slice>_<run>.pkl for the overlay video.
"""
import json
import pickle
import sys
from collections import Counter
from multiprocessing import Pool
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "scripts")]
import cv2  # noqa: E402
import numpy as np  # noqa: E402

from euroc import Sequence  # noqa: E402
from reference.models import lk_fixed  # noqa: E402
from reference.models.pyramid import build_pyramid  # noqa: E402
from reference.models.tracker import (FixedBackend, FloatBackend, OpenCVBackend,  # noqa: E402
                                      Tracker)

SLICES = {"easy": ("V1_01_easy", 100, 600), "fast": ("V1_03_difficult", 900, 400)}
BACKENDS = {"fixed": FixedBackend, "float": FloatBackend, "opencv": OpenCVBackend}
RUNS = {k: (v, False) for k, v in BACKENDS.items()}
RUNS["fixed_gyro"] = (FixedBackend, True)
RUNS["fixed_gyro_2x5"] = (lambda: FixedBackend(lk_fixed.FixedConfig(levels=2, iters=5)), True)
GAP = 10            # frames between the two views in the long-baseline check


def full_run(job):
    """Each backend keeps its own points for the whole slice."""
    slice_name, kind = job
    cv2.setNumThreads(1)
    seq = Sequence(*SLICES[slice_name])
    make, seeded = RUNS[kind]
    backend = make()
    bias = seq.still_gyro_bias() if seeded else None
    tr = Tracker(backend)
    frames, status, iters = [], Counter(), []
    for i in range(len(seq)):
        predict = (lambda p, i=i: seq.predict(i - 1, p, bias)) if seeded and i else None
        r = tr.step(seq.image(i), predict)
        frames.append(r)
        iters.append(r.iters)
        if kind.startswith("fixed") and r.tracked:
            status.update(lk_fixed.STATUS_NAMES[s] for s in backend.status)
    err = {1: [], GAP: []}
    for g in err:
        for i in range(len(seq) - g):
            a, b = frames[i], frames[i + g]
            _, ia, ib = np.intersect1d(a.ids, b.ids, return_indices=True)
            if len(ia) and seq.has_truth(i) and seq.has_truth(i + g):
                err[g].append(seq.epipolar_error(i, i + g, a.pts[ia], b.pts[ib]))
    age = Counter(int(k) for f in frames for k in f.ids)
    # Tracks still alive at the end are cut short, so they are left out of the length figure.
    ended = [n for k, n in age.items() if k not in set(frames[-1].ids.tolist())]
    tracked, lost = sum(f.tracked for f in frames), sum(f.lost for f in frames)
    it = np.concatenate(iters)
    e1, eg = np.concatenate(err[1]), np.concatenate(err[GAP])
    per_frame = np.array([f.sum() for f in iters if len(f)])
    res = dict(frames=len(seq), kept_per_frame=1 - lost / tracked,
               points_mean=float(np.mean([len(f.ids) for f in frames])),
               points_min=int(min(len(f.ids) for f in frames[1:])),
               life_median=float(np.median(ended)), life_mean=float(np.mean(ended)),
               epi1_median=float(np.median(e1)), epi1_over3=float((e1 > 3).mean()),
               epi10_median=float(np.median(eg)), epi10_over3=float((eg > 3).mean()))
    if kind != "opencv":
        res |= dict(iters_mean=it.mean(0).tolist(), iters_p95=np.percentile(it, 95, axis=0).tolist(),
                    iters_at_limit=(it == backend.cfg.iters).mean(0).tolist(),
                    iters_frame_mean=float(per_frame.mean()), iters_frame_max=int(per_frame.max()))
    if kind.startswith("fixed"):
        res["status"] = dict(status)
        (ROOT / "out/m1").mkdir(parents=True, exist_ok=True)
        with (ROOT / f"out/m1/tracks_{slice_name}_{kind}.pkl").open("wb") as f:
            pickle.dump([(r.ids, r.pts) for r in frames], f)
    return (slice_name, kind), res


def same_points(job):
    """Give all backends the same starting points in every frame pair."""
    slice_name, first, last = job
    cv2.setNumThreads(1)
    name, start, _ = SLICES[slice_name]
    seq = Sequence(name, start + first, last - first + 1)
    with (ROOT / f"out/m1/tracks_{slice_name}_fixed.pkl").open("rb") as f:
        tracks = pickle.load(f)[first:last + 1]
    be = {k: v() for k, v in BACKENDS.items()}
    rows, prev = [], build_pyramid(seq.image(0))
    for i in range(1, len(seq)):
        cur = build_pyramid(seq.image(i))
        p = tracks[i - 1][1]
        out = {k: b.track(prev, cur, p) for k, b in be.items()}
        ok = {k: v[1] & (v[2] <= 12) for k, v in out.items()}
        d = lambda a, b: np.linalg.norm(out[a][0] - out[b][0], axis=1)  # noqa: E731
        rows.append(np.stack([ok["fixed"], ok["float"], ok["opencv"], d("fixed", "float"),
                              d("float", "opencv"), d("fixed", "opencv")], 1))
        prev = cur
    return slice_name, np.concatenate(rows)


def compare(rows):
    fx, fl, cv = (rows[:, i] > 0 for i in range(3))
    res = dict(points=len(rows), kept=dict(fixed=fx.mean(), float=fl.mean(), opencv=cv.mean()))
    for label, col, both in (("fixed_float", 3, fx & fl), ("float_opencv", 4, fl & cv),
                             ("fixed_opencv", 5, fx & cv)):
        d = rows[both, col]
        res[label] = dict(median=np.median(d), p95=np.percentile(d, 95), p99=np.percentile(d, 99),
                          over_half_px=(d > 0.5).mean())
    return res


if __name__ == "__main__":
    with Pool(4) as pool:
        full = dict(pool.imap_unordered(full_run, [(s, k) for s in SLICES for k in RUNS]))
        jobs = [(s, a, min(a + 100, SLICES[s][2] - 1)) for s in SLICES
                for a in range(0, SLICES[s][2] - 1, 100)]
        parts = pool.map(same_points, jobs, chunksize=1)
    result = {}
    for s in SLICES:
        result[s] = dict(sequence=SLICES[s], runs={k: full[s, k] for k in RUNS},
                         same_points=compare(np.concatenate([r for n, r in parts if n == s])))
    text = json.dumps(result, indent=1, default=float)
    (ROOT / "out/m1/tracking.json").write_text(text)
    for s, r in result.items():
        print(f"\n{s} slice, {SLICES[s][0]} frames {SLICES[s][1]} to {SLICES[s][1] + SLICES[s][2] - 1}")
        print(f"{'run':16}{'kept/frame':>11}{'points':>8}{'life mean':>10}{'line err 1':>11}{'line err 10':>12}{'iters/frame':>12}")
        for k, v in r["runs"].items():
            print(f"{k:16}{100 * v['kept_per_frame']:10.1f}%{v['points_mean']:8.1f}{v['life_mean']:10.1f}"
                  f"{v['epi1_median']:11.3f}{v['epi10_median']:12.3f}{v.get('iters_frame_mean', 0):12.0f}")
        for k in ("fixed_float", "float_opencv", "fixed_opencv"):
            d = r["same_points"][k]
            print(f"same points, {k}: median {d['median']:.4f}, 95% {d['p95']:.4f} px")
