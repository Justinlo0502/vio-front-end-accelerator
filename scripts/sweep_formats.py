#!/usr/bin/env python3
"""Measure how each fixed-point width changes tracking error.

    python scripts/sweep_formats.py [noise] [contrast]

noise is in grey levels (default 2); contrast scales the picture first (default 1).

Writes out/m1/sweep_noise<noise>_contrast<contrast>.json.
"""
import json
import os
import sys
from dataclasses import replace
from multiprocessing import Pool
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "scripts")]
import numpy as np  # noqa: E402

from known_motion import NOISE, make_pairs  # noqa: E402
from reference.models import lk_fixed, lk_float  # noqa: E402
from reference.models.pyramid import build_pyramid  # noqa: E402

BASE = lk_fixed.FixedConfig()
SWEEPS = {
    "pos_f": (3, 4, 5, 6, 7, 8, 10),
    "pix_f": (0, 1, 2, 3, 4, 6, 8),
    "grad_f": (0, 1, 2, 3, 4, 5),
    "solve_b": (8, 10, 12, 14, 16, 18, 24),
    "iters": (2, 3, 5, 7, 10, 20),
    "eps_px": (1 / 128, 1 / 64, 1 / 32, 1 / 16, 1 / 8),
    "max_move": (4, 6, 8, 12, None),
    "win": (9, 11, 13, 15, 17, 21),
}
# Whole sets of widths. "wide" is the architecture draft's first proposal.
COMBOS = {
    "chosen": {},
    "wide": dict(pos_f=8, pix_f=6, grad_f=5),
    "narrower": dict(pos_f=5, pix_f=3, grad_f=2),
    "narrowest": dict(pos_f=4, pix_f=2, grad_f=1, solve_b=14),
    "8-bit pixels": dict(pix_f=0, grad_f=0),
}


def summary(err, ok, extra=None):
    good = ok & (err < 1)
    r = dict(points=len(err), kept=float(ok.mean()), within_1px=float(good.mean()),
             wrong=float((ok & (err >= 1)).mean()), median=float(np.median(err[good])),
             p95=float(np.percentile(err[good], 95)), rms=float(np.sqrt((err[good] ** 2).mean())))
    return r | (extra or {})


def clean(img):
    """The proposed 3x3 [1 2 1] smoothing filter, with one rounding."""
    p = np.pad(img.astype(int), 1, mode="reflect")
    p = p[:-2] + 2 * p[1:-1] + p[2:]
    p = p[:, :-2] + 2 * p[:, 1:-1] + p[:, 2:]
    return ((p + 8) >> 4).astype(np.uint8)


def load(pairs):
    return [(px, build_pyramid(a), build_pyramid(b), p, q) for px, a, b, p, q in pairs]


def run(job):
    label, kind, cfg = job
    err, ok, iters, motion = [], [], [], []
    for px, a, b, p, q in DATA:
        if kind == "cleaned":
            a, b = build_pyramid(clean(a[0])), build_pyramid(clean(b[0]))
        if kind == "float":
            out, good, _, it = lk_float.track(a, b, p, cfg)
        else:
            one = 1 << cfg.pos_f
            fp = np.rint(p * one).astype(np.int64)
            out, status, _, it = lk_fixed.track(a, b, fp, cfg)
            out, good = p + (out - fp) / one, status == lk_fixed.OK
        err.append(np.linalg.norm(out - q, axis=1))
        ok.append(good)
        iters.append(it)
        motion.append(np.full(len(p), px))
    err, ok, iters, motion = map(np.concatenate, (err, ok, iters, motion))
    r = summary(err, ok, dict(iters=iters.mean(0).tolist()))
    r["by_motion"] = {int(m): summary(err[motion == m], ok[motion == m]) for m in np.unique(motion)}
    return label, r


def _pairs(args):
    return make_pairs(*args)


if __name__ == "__main__":
    noise = float(sys.argv[1]) if len(sys.argv) > 1 else NOISE
    contrast = float(sys.argv[2]) if len(sys.argv) > 2 else 1.0
    jobs = [("V1_01_easy", [f], (3, 10, 20), f, noise, contrast) for f in range(150, 2700, 220)]
    jobs += [("V1_03_difficult", [f], (3, 10, 20), f, noise, contrast) for f in range(150, 2000, 160)]
    n = os.cpu_count()
    with Pool(n) as pool:
        DATA = load([x for part in pool.map(_pairs, jobs, chunksize=1) for x in part])
    todo = [("float", "float", lk_float.FloatConfig())]
    todo += [(f"combo:{k}", "fixed", replace(BASE, **v)) for k, v in COMBOS.items()]
    todo += [("cleanup filter", "cleaned", BASE)]
    todo += [(f"{k}={v}", "fixed", replace(BASE, **{k: v})) for k, vs in SWEEPS.items() for v in vs]
    with Pool(n) as pool:                   # started after DATA exists, so workers inherit it
        res = dict(pool.imap(run, todo, chunksize=1))
    out = ROOT / "out/m1"
    out.mkdir(parents=True, exist_ok=True)
    (out / f"sweep_noise{noise:g}_contrast{contrast:g}.json").write_text(json.dumps(res, indent=1))
    print(f"noise {noise:g}, contrast {contrast:g}: {len(DATA)} image pairs, {res['float']['points']} points")
    print(f"{'setting':22}{'kept%':>7}{'<1px%':>7}{'wrong%':>7}{'median':>8}{'p95':>7}{'rms':>7}  iterations L0/L1/L2")
    for k, r in res.items():
        print(f"{k:22}{100 * r['kept']:7.1f}{100 * r['within_1px']:7.1f}{100 * r['wrong']:7.2f}{r['median']:8.4f}"
              f"{r['p95']:7.3f}{r['rms']:7.4f}  " + "/".join(f"{i:.1f}" for i in r["iters"]))
