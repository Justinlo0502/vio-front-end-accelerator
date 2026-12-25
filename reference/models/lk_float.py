"""Floating-point pyramidal Lucas-Kanade point tracker.

What it does, in plain words: take a 15x15 patch around a point in the old frame and find
the shift (dx, dy) that makes the new frame look the same there. The image slopes
(gradients) say how brightness changes if the patch moves a little, so comparing the two
patches gives a small 2x2 linear equation for the shift:

    G * step = b      G = sum of slope products,  b = sum of (difference * slope)

Solve, move, and repeat until the step is tiny. Do this on the smallest image first, then
double the shift and refine on the next larger one.

This follows the algorithm of OpenCV's calcOpticalFlowPyrLK (Bouguet's method) but in
plain float64. It is the accuracy yardstick for lk_fixed.py.
"""
from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True)
class FloatConfig:
    win: int = 15
    levels: int = 3
    iters: int = 10
    eps: float = 1 / 32         # stop when the step is below this many pixels
    min_eig: float = 1e-4 * 1024  # texture limit: smallest eigenvalue of G / win^2, (grey/px)^2


def sample(img, x, y, size):
    """Bilinear size x size patches centred on (x, y). Off-image pixels repeat the edge."""
    h, w = img.shape
    r = np.arange(size) - size // 2
    ix, iy = np.floor(x).astype(np.int64), np.floor(y).astype(np.int64)
    fx, fy = (x - ix)[:, None, None], (y - iy)[:, None, None]
    c = ix[:, None, None] + r[None, None, :]
    q = iy[:, None, None] + r[None, :, None]
    c0, c1 = np.clip(c, 0, w - 1), np.clip(c + 1, 0, w - 1)
    r0, r1 = np.clip(q, 0, h - 1), np.clip(q + 1, 0, h - 1)
    top = img[r0, c0] * (1 - fx) + img[r0, c1] * fx
    bot = img[r1, c0] * (1 - fx) + img[r1, c1] * fx
    return top * (1 - fy) + bot * fy


def scharr(p):
    """Slope in x and y (grey levels per pixel) of patches, using the 3x3 Scharr filter."""
    dx = p[:, :, 2:] - p[:, :, :-2]
    dy = p[:, 2:, :] - p[:, :-2, :]
    gx = (3 * dx[:, :-2] + 10 * dx[:, 1:-1] + 3 * dx[:, 2:]) / 32
    gy = (3 * dy[:, :, :-2] + 10 * dy[:, :, 1:-1] + 3 * dy[:, :, 2:]) / 32
    return gx, gy


def track(prev_pyr, next_pyr, pts, cfg=FloatConfig(), guess=None):
    """pts (N, 2) as x, y; guess: starting positions in the new frame (default pts).

    Returns new points, ok flags, mean abs difference and iterations[N, levels].
    """
    pts = np.asarray(pts, np.float64).reshape(-1, 2)
    guess = pts if guess is None else np.asarray(guess, np.float64).reshape(-1, 2)
    n = len(pts)
    d = (guess - pts) / 2 ** cfg.levels         # doubled on entry to each level
    ok = np.ones(n, bool)
    residual = np.zeros(n)
    iters = np.zeros((n, cfg.levels), int)
    area = cfg.win ** 2

    for lv in range(cfg.levels - 1, -1, -1):
        prev, nxt = prev_pyr[lv].astype(float), next_pyr[lv].astype(float)
        h, w = prev.shape
        d = d * 2
        base = pts / 2 ** lv
        big = sample(prev, base[:, 0], base[:, 1], cfg.win + 2)
        gx, gy = scharr(big)
        tmpl = big[:, 1:-1, 1:-1]
        gxx, gxy, gyy = ((a * b).sum((1, 2)) for a, b in ((gx, gx), (gx, gy), (gy, gy)))
        eig = (gxx + gyy - np.sqrt((gxx - gyy) ** 2 + 4 * gxy ** 2)) / 2 / area
        usable = eig >= cfg.min_eig
        start = d.copy()
        active = usable & ok
        inside = np.ones(n, bool)
        for _ in range(cfg.iters):
            k = np.flatnonzero(active)
            if len(k) == 0:
                break
            cur = base[k] + d[k]
            isin = (cur >= 0).all(1) & (cur[:, 0] <= w - 1) & (cur[:, 1] <= h - 1)
            inside[k[~isin]] = False
            active[k[~isin]] = False
            k, cur = k[isin], cur[isin]
            iters[k, lv] += 1
            e = sample(nxt, cur[:, 0], cur[:, 1], cfg.win) - tmpl[k]
            bx, by = (e * gx[k]).sum((1, 2)), (e * gy[k]).sum((1, 2))
            det = gxx[k] * gyy[k] - gxy[k] ** 2
            step = np.stack([gyy[k] * bx - gxy[k] * by, gxx[k] * by - gxy[k] * bx], 1) / det[:, None]
            d[k] -= step
            active[k[np.abs(step).max(1) <= cfg.eps]] = False
        bad = ~(usable & inside)
        if lv:
            d[bad] = start[bad]         # a failed coarse level is skipped
        else:
            ok &= ~bad                  # a failed full-size level loses the point

    out = pts + d
    h, w = prev_pyr[0].shape
    ok &= (out >= 0).all(1) & (out[:, 0] <= w - 1) & (out[:, 1] <= h - 1)
    k = np.flatnonzero(ok)
    if len(k):
        a = sample(prev_pyr[0].astype(float), pts[k, 0], pts[k, 1], cfg.win)
        b = sample(next_pyr[0].astype(float), out[k, 0], out[k, 1], cfg.win)
        residual[k] = np.abs(a - b).mean((1, 2))
    return out, ok, residual, iters
