"""Real EuRoC pictures moved by an exactly known amount, to measure true pixel error."""
import cv2
import numpy as np
from scipy.ndimage import map_coordinates, spline_filter

from euroc import Sequence
from reference.models import corners

W, H = 752, 480
NOISE = 2.0         # grey levels of fresh camera noise added to each view


def warp(coeff, M):
    """View whose pixel p shows scene point M^-1 p. Quintic spline: position error is tiny.

    cv2.warpAffine is not accurate enough here: it moved test images by up to 0.05 pixel.
    """
    y, x = np.mgrid[0:H, 0:W].astype(float)
    q = np.linalg.inv(M) @ np.stack([x.ravel(), y.ravel(), np.ones(W * H)])
    return map_coordinates(coeff, [q[1] / q[2], q[0] / q[2]], order=5, prefilter=False,
                           mode="mirror").reshape(H, W)


def apply(M, p):
    q = np.c_[p, np.ones(len(p))] @ M.T
    return q[:, :2] / q[:, 2:]


def make_pairs(name, frames, motions=(3, 10, 20), seed=0, noise=NOISE, contrast=1.0):
    """List of (motion, image a, image b, points in a, true points in b)."""
    seq, rng = Sequence(name), np.random.default_rng(seed)
    K = seq.K
    out = []
    for i in frames:
        coeff = spline_filter(128 + contrast * (seq.image(i) - 128.0), order=5, mode="mirror")
        for px in motions:
            axis = rng.normal(size=3)
            axis /= np.linalg.norm(axis[:2])
            half = []
            for sign in (-0.5, 0.5):        # move both views, so neither is the untouched one
                R = cv2.Rodrigues(axis * sign * px / K[0, 0])[0]
                S = np.eye(3)
                S[:2, 2] = rng.uniform(-1, 1, 2)
                half.append(S @ K @ R @ np.linalg.inv(K))
            a, b = (np.clip(np.rint(warp(coeff, M) + rng.normal(0, 1, (H, W)) * noise), 0, 255)
                    .astype(np.uint8) for M in half)
            x, y, _ = corners.best_per_cell(corners.shi_tomasi(a), max(1, corners.MIN_SCORE * contrast ** 2))
            p = np.stack([x, y], 1)[:100] + rng.integers(0, 256, (min(len(x), 100), 2)) / 256
            q = apply(half[1] @ np.linalg.inv(half[0]), p)
            m = 14      # keep points whose window stays on both images
            keep = ((q > m) & (q < [W - 1 - m, H - 1 - m]) & (p > m)
                    & (p < [W - 1 - m, H - 1 - m])).all(1)
            out.append((px, a, b, p[keep], q[keep]))
    return out
