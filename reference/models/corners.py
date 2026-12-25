"""Corner finder: Shi-Tomasi score in integer arithmetic, plus grid-based selection.

A good point to track is one where the picture changes in every direction (a corner). On a
flat wall or along a straight edge, a patch looks the same after some shifts, so its motion
is ambiguous. Shi-Tomasi measures the weakest direction of change around each pixel, which
is the same quantity the tracker needs to be large.
"""
import numpy as np

SUM_SHIFT = 8        # 24-bit window sums are cut to 16 bits before the score
BORDER = 16          # no corners closer than this to the image edge
CELL_W, CELL_H = 47, 48      # 752x480 -> 16 x 10 = 160 cells
MIN_SCORE = 30


def _box3(v):
    """Sum over 3x3 neighbourhoods, zero outside the image."""
    p = np.pad(v, 1)
    r = p[:, :-2] + p[:, 1:-1] + p[:, 2:]
    return r[:-2] + r[1:-1] + r[2:]


def shi_tomasi(img):
    """uint8 image -> score, 16 bits: smallest eigenvalue scaled by 2^-8."""
    p = np.pad(img.astype(np.int64), 1, mode="edge")
    dx, dy = p[:, 2:] - p[:, :-2], p[2:] - p[:-2]
    gx = dx[:-2] + 2 * dx[1:-1] + dx[2:]                # Sobel, s11
    gy = dy[:, :-2] + 2 * dy[:, 1:-1] + dy[:, 2:]
    a, b, c = (_box3(v) >> SUM_SHIFT for v in (gx * gx, gx * gy, gy * gy))
    # Integer square root. float64 is exact here because the argument is below 2^34.
    root = np.floor(np.sqrt(((a - c) ** 2 + 4 * b * b).astype(np.float64))).astype(np.int64)
    return np.maximum(a + c - root, 0) >> 1


def local_max(score):
    """Keep a pixel only if it beats its 8 neighbours. Ties go to the earlier pixel."""
    p = np.pad(score, 1, constant_values=-1)
    h, w = score.shape
    keep = np.ones_like(score, bool)
    for dy in (-1, 0, 1):
        for dx in (-1, 0, 1):
            if (dy, dx) == (0, 0):
                continue
            n = p[1 + dy:1 + dy + h, 1 + dx:1 + dx + w]
            keep &= (score > n) if (dy, dx) < (0, 0) else (score >= n)
    return np.where(keep, score, 0)


def cell_of(x, y):
    return (np.asarray(y) // CELL_H).astype(int), (np.asarray(x) // CELL_W).astype(int)


def best_per_cell(score, min_score=MIN_SCORE):
    """Best corner of each grid cell, strongest first: arrays x, y, score."""
    s = local_max(score)
    s[:BORDER] = s[-BORDER:] = 0
    s[:, :BORDER] = s[:, -BORDER:] = 0
    h, w = s.shape
    found = []
    for y0 in range(0, h, CELL_H):
        for x0 in range(0, w, CELL_W):
            cell = s[y0:y0 + CELL_H, x0:x0 + CELL_W]
            j = int(cell.argmax())
            y, x = divmod(j, cell.shape[1])
            if cell[y, x] >= min_score:
                found.append((int(cell[y, x]), x0 + x, y0 + y))
    found.sort(key=lambda t: -t[0])         # stable: ties stay in raster order
    a = np.array(found, np.int64).reshape(-1, 3)
    return a[:, 1], a[:, 2], a[:, 0]
