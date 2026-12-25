"""Checks for the floating-point and fixed-point point trackers."""
import json
from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np
import pytest

from conftest import noise, texture

GOLDEN = Path(__file__).parent / "golden" / "lk_fixed.json"


def grid(step=40, margin=60):
    y, x = np.mgrid[margin:480 - margin:step, margin:752 - margin:step]
    return np.stack([x.ravel(), y.ravel()], 1).astype(float)


@lru_cache
def _big_texture(seed):
    return texture(4 * 560, 4 * 832, seed, blur=12).astype(np.uint16)


def shifted_pair(dx, dy, seed=0):
    """Two views of one texture, the second moved by exactly (dx, dy), in quarter pixels.

    Both views average 4x4 blocks of a picture four times larger, so the shift is exact.
    Moving an image with cv2.warpAffine instead is off by up to 0.05 pixel, which is more
    than the tracker's own error.
    """
    def view(sx, sy):
        x0, y0 = 160 - round(4 * sx), 160 - round(4 * sy)
        v = _big_texture(seed)[y0:y0 + 1920, x0:x0 + 3008]
        return ((v.reshape(480, 4, 752, 4).sum((1, 3)) + 8) // 16).astype(np.uint8)
    return view(0, 0), view(dx, dy)


@pytest.fixture
def pyr(load):
    return load("pyramid").build_pyramid


@pytest.mark.parametrize("dx,dy", [(0, 0), (3.25, -1.5), (-14.5, 9.25), (10.25, 0.75)])
@pytest.mark.parametrize("kind", ["float", "fixed"])
def test_known_shift(load, pyr, kind, dx, dy):
    a, b = shifted_pair(dx, dy)
    p = grid()
    lk = load(f"lk_{kind}")
    if kind == "float":
        out, ok, _, _ = lk.track(pyr(a), pyr(b), p)
    else:
        out, status, _, _ = lk.track(pyr(a), pyr(b), (p * 64).astype(np.int64))
        out, ok = out / 64, status == 0
    err = np.linalg.norm(out - p - (dx, dy), axis=1)[ok]
    assert ok.mean() > 0.95
    assert np.median(err) < 0.03 and np.percentile(err, 95) < 0.08


def test_float_agrees_with_opencv(load, pyr):
    a, b = shifted_pair(7.25, -4, seed=4)
    p = grid()
    out, ok, _, _ = load("lk_float").track(pyr(a), pyr(b), p)
    cv, st, _ = cv2.calcOpticalFlowPyrLK(
        a, b, p.astype(np.float32).reshape(-1, 1, 2), None, winSize=(15, 15), maxLevel=2,
        criteria=(cv2.TERM_CRITERIA_COUNT | cv2.TERM_CRITERIA_EPS, 10, 1 / 32))
    both = ok & (st.ravel() > 0)
    assert both.mean() > 0.95
    assert np.percentile(np.linalg.norm(out - cv.reshape(-1, 2), axis=1)[both], 95) < 0.05


def test_flat_image_loses_every_point(load, pyr):
    lk = load("lk_fixed")
    p = pyr(np.full((480, 752), 77, np.uint8))
    _, status, _, iters = lk.track(p, p, (grid() * 64).astype(np.int64))
    assert (status == lk.LOST_FLAT).all() and (iters == 0).all()


def test_straight_edge_is_flat(load, pyr):
    lk = load("lk_fixed")
    img = np.full((480, 752), 40, np.uint8)
    img[:, 376:] = 200
    p = pyr(img)
    _, status, _, _ = lk.track(p, p, np.array([[376, 240]]) * 64)
    assert status[0] == lk.LOST_FLAT


def test_point_leaving_the_image_is_lost(load, pyr):
    lk = load("lk_fixed")
    a, b = shifted_pair(-5, 0)
    pts = np.array([[12, 240], [740, 240], [376, 240]]) * 64
    _, status, _, _ = lk.track(pyr(a), pyr(b), pts)
    assert status.tolist() == [lk.LOST_OOB, lk.OK, lk.OK]


def test_unrelated_frames_are_rejected(load, pyr):
    lk = load("lk_fixed")
    _, status, _, _ = lk.track(pyr(texture(480, 752, 1)), pyr(texture(480, 752, 50)),
                               (grid() * 64).astype(np.int64))
    assert (status != lk.OK).mean() > 0.5


@pytest.mark.parametrize("seed", [0, 1, 2])
def test_worst_case_images_never_overflow(load, pyr, seed):
    """Hard black and white pictures push the sums to their limits; fits() raises on overflow."""
    lk = load("lk_fixed")
    size = (1, 4, 9)[seed]
    n = noise(480 // size + 1, 752 // size + 1, seed)
    a = np.where(n > 127, 255, 0).astype(np.uint8).repeat(size, 0).repeat(size, 1)[:480, :752]
    pts = noise(300, 2, seed + 9) * np.array([752, 480]) // 4 + noise(300, 2, seed + 7) % 64
    pts = np.minimum(pts, np.array([751, 479]) * 64)       # includes points on the edges
    lk.track(pyr(a), pyr(255 - a), pts)
    lk.track(pyr(a), pyr(np.roll(a, 3, 1)), pts)


@pytest.mark.parametrize("levels", [1, 2, 3])
def test_guess_is_used_and_inputs_are_untouched(load, pyr, levels):
    lk = load("lk_fixed")
    a, b = shifted_pair(12.25, -6.5)
    p = (grid() * 64).astype(np.int64)
    guess = p + np.array([12 * 64, -6 * 64])
    p0, g0 = p.copy(), guess.copy()
    out, status, _, _ = lk.track(pyr(a), pyr(b), p, lk.FixedConfig(levels=levels), guess=guess)
    assert (p == p0).all() and (guess == g0).all()
    err = np.linalg.norm((out - p) / 64 - (12.25, -6.5), axis=1)
    assert (status == lk.OK).mean() > 0.95 and np.median(err) < 0.03


def test_solver_matches_exact_division(load):
    lk = load("lk_fixed")
    r = np.random.default_rng(0)
    a = r.integers(1 << 16, 1 << 31, 500)
    c = r.integers(1 << 16, 1 << 31, 500)
    b = (np.sqrt(a.astype(float) * c) * r.uniform(-0.8, 0.8, 500)).astype(np.int64)
    want = r.uniform(-3, 3, (500, 2))
    # matrix units are (1/8)^2 and vector units 1/8 * 1/16, hence the factor 2
    b1 = np.rint(2 * (a * want[:, 0] + b * want[:, 1])).astype(np.int64)
    b2 = np.rint(2 * (b * want[:, 0] + c * want[:, 1])).astype(np.int64)
    d, good = lk.solve(a, b, c, b1, b2, lk.FixedConfig())
    assert good.all()
    # the step is cut to 1/64 pixel, so about half of that is expected
    assert np.median(np.abs(d / 64 - want)) < 0.012


def golden_result(lk, build):
    big = texture(520, 792, 12)
    a, b = big[20:500, 20:772], big[14:494, 25:777]          # an exact (-5, +6) pixel move
    b = ((3 * b.astype(int) + np.roll(b, 1, 1) + 2) >> 2).astype(np.uint8)
    pts = np.stack([noise(40, 1, 21)[:, 0] * 180 + 900, noise(40, 1, 22)[:, 0] * 110 + 900], 1)
    trace = []
    q, status, sad, iters = lk.track(build(a), build(b), pts, trace=trace)
    return dict(q=q.tolist(), status=status.tolist(), sad=sad.tolist(), iters=iters.tolist(),
                trace=[t for t in trace if t[0] < 4])


def test_golden_bits(load, pyr):
    """Frozen output. A change here means the RTL has to change too."""
    got = golden_result(load("lk_fixed"), pyr)
    assert got == json.loads(GOLDEN.read_text())


if __name__ == "__main__":              # python tests/test_lk.py rewrites the golden file
    from reference.models import lk_fixed, pyramid
    GOLDEN.parent.mkdir(exist_ok=True)
    GOLDEN.write_text(json.dumps(golden_result(lk_fixed, pyramid.build_pyramid)) + "\n")
