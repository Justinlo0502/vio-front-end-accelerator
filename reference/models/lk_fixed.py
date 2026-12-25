"""Fixed-point pyramidal Lucas-Kanade tracker. THE RTL MUST MATCH THIS BIT FOR BIT.

Same algorithm as lk_float.py (read that first), using integers only. It follows section 4
of docs/architecture/interfaces.md. Every intermediate value has a declared width; fits()
raises OverflowError if a value ever breaks it.

Notation: "u8.4" is unsigned with 8 whole and 4 fraction bits; "s11.6" adds a sign bit.
"""
from dataclasses import dataclass

import numpy as np

OK, LOST_FLAT, LOST_RANGE, LOST_OOB, LOST_ERR = range(5)
STATUS_NAMES = ("OK", "LOST_FLAT", "LOST_RANGE", "LOST_OOB", "LOST_ERR")


@dataclass(frozen=True)
class FixedConfig:
    win: int = 15
    levels: int = 3
    iters: int = 10
    pos_f: int = 6          # fraction bits of a position, and of the bilinear weights
    pix_f: int = 4          # fraction bits of an interpolated pixel
    grad_f: int = 3         # fraction bits of a slope (grey levels per pixel)
    solve_b: int = 18       # signed width of the matrix and vector entries while solving
    eps_px: float = 1 / 32  # stop when both steps are at or below this
    max_move: int = 8       # whole pixels a point may move per level (None: no limit)
    border: int = 8         # a point ending closer than this to the image edge is lost
    min_eig: float = 1e-4 * 1024    # texture limit, (grey/pixel)^2; OpenCV's default
    max_sad: float = 12.0   # largest mean grey-level difference of a good match

    @property
    def eps(self):
        return int(self.eps_px * 2 ** self.pos_f)

    @property
    def eig_limit(self):
        return int(self.min_eig * self.win ** 2 * 4 ** self.grad_f)

    @property
    def sad_limit(self):
        return int(self.max_sad * self.win ** 2 * 2 ** self.pix_f)

    @property
    def sum_bits(self):
        return int(np.ceil(np.log2(self.win ** 2)))


def fits(v, bits, signed, name):
    lo, hi = (-(1 << (bits - 1)), (1 << (bits - 1)) - 1) if signed else (0, (1 << bits) - 1)
    if np.size(v) and (np.min(v) < lo or np.max(v) > hi):
        raise OverflowError(f"{name} needs more than {bits} bits: {np.min(v)}..{np.max(v)}")
    return v


def rnd(v, n):
    """Shift right by n and round half up. The only rounding rule used."""
    return v if n == 0 else (v + (1 << (n - 1))) >> n


def msb(v):
    """Index of the highest set bit (a leading-one detector). msb(0) is 0."""
    v = np.array(v, np.int64)
    n = np.zeros_like(v)
    for s in (32, 16, 8, 4, 2, 1):
        big = (v >> s) > 0
        n += np.where(big, s, 0)
        v = np.where(big, v >> s, v)
    return n


def sample(img, q, size, cfg):
    """size x size bilinear patches centred on q = (x, y). Off-image pixels repeat the edge."""
    f, one = cfg.pos_f, 1 << cfg.pos_f
    h, w = img.shape
    r = np.arange(size) - size // 2
    x, y = q[:, 0], q[:, 1]
    fx, fy = (x & (one - 1))[:, None, None], (y & (one - 1))[:, None, None]
    c = (x >> f)[:, None, None] + r[None, None, :]
    v = (y >> f)[:, None, None] + r[None, :, None]
    c0, c1 = np.clip(c, 0, w - 1), np.clip(c + 1, 0, w - 1)
    r0, r1 = np.clip(v, 0, h - 1), np.clip(v + 1, 0, h - 1)
    img = img.astype(np.int64)
    top = (one - fx) * img[r0, c0] + fx * img[r0, c1]
    bot = (one - fx) * img[r1, c0] + fx * img[r1, c1]
    total = fits((one - fy) * top + fy * bot, 8 + 2 * f, False, "bilinear sum")
    return fits(rnd(total, 2 * f - cfg.pix_f), 8 + cfg.pix_f, False, "pixel")


def gradients(p, cfg):
    """Scharr slopes from (win+2) square patches. The raw sum is 32x the slope."""
    dx = p[:, :, 2:] - p[:, :, :-2]
    dy = p[:, 2:, :] - p[:, :-2, :]
    gx = 3 * dx[:, :-2] + 10 * dx[:, 1:-1] + 3 * dx[:, 2:]
    gy = 3 * dy[:, :, :-2] + 10 * dy[:, :, 1:-1] + 3 * dy[:, :, 2:]
    n = cfg.pix_f + 5 - cfg.grad_f
    return tuple(fits(rnd(g, n), 8 + cfg.grad_f, True, "slope") for g in (gx, gy))


def textured(a11, a12, a22, cfg):
    """Is the smallest eigenvalue at least the limit? Tested without a square root."""
    t = cfg.eig_limit
    # float would lose bits here, and the products need up to 66 bits: use Python integers
    p, q, r = (a11 - t).astype(object), (a22 - t).astype(object), a12.astype(object)
    return (a11 + a22 >= 2 * t) & (p * q >= r * r).astype(bool)


def solve(a11, a12, a22, b1, b2, cfg):
    """Solve A * d = b for the step d, in position units. Returns d and det > 0."""
    top = cfg.solve_b - 2
    sh = np.maximum(0, msb(np.maximum(a11, a22)) - top)
    sb = np.maximum(0, msb(np.maximum(np.abs(b1), np.abs(b2))) - top)
    a11, a12, a22 = a11 >> sh, a12 >> sh, a22 >> sh
    b1, b2 = b1 >> sb, b2 >> sb
    for v in (a11, a12, a22, b1, b2):
        fits(v, cfg.solve_b, True, "solver entry")
    det = a11 * a22 - a12 * a12
    good = det > 0
    det = np.where(good, det, 1)
    e = sb - sh + cfg.pos_f + cfg.grad_f - cfg.pix_f
    lim = (8 << cfg.pos_f) - 1                    # just under 8 pixels
    d = []
    for n in (a22 * b1 - a12 * b2, a11 * b2 - a12 * b1):
        mag = (np.abs(n) << np.maximum(e, 0)) // (det << np.maximum(-e, 0))
        d.append(np.sign(n) * np.minimum(mag, lim))
    return np.stack(d, 1), good


def track(prev_pyr, next_pyr, pts, cfg=FixedConfig(), guess=None, trace=None):
    """Track pts (N, 2), int64 x, y with cfg.pos_f fraction bits.

    guess: starting position in the new frame (default: the old position).
    trace: pass a list to collect per-iteration values for RTL debugging.
    Returns (new pts, status, sad, iterations[N, levels]). iterations[:, 0] is full size.
    """
    pts = np.asarray(pts, np.int64).reshape(-1, 2)
    guess = pts if guess is None else np.asarray(guess, np.int64).reshape(-1, 2)
    n, f = len(pts), cfg.pos_f
    q = rnd(guess, cfg.levels - 1).copy()        # never change the caller's array
    status = np.zeros(n, int)
    sad = np.zeros(n, np.int64)
    iters = np.zeros((n, cfg.levels), int)
    g_bits, r_bits = 7 + cfg.grad_f, 8 + cfg.pix_f          # magnitude bits

    for lv in range(cfg.levels - 1, -1, -1):
        if lv < cfg.levels - 1:
            q = q * 2
        start = q.copy()
        big = sample(prev_pyr[lv], rnd(pts, lv), cfg.win + 2, cfg)
        gx, gy = gradients(big, cfg)
        tmpl = big[:, 1:-1, 1:-1]
        a11 = fits((gx * gx).sum((1, 2)), 2 * g_bits + cfg.sum_bits, False, "A11")
        a22 = fits((gy * gy).sum((1, 2)), 2 * g_bits + cfg.sum_bits, False, "A22")
        a12 = fits((gx * gy).sum((1, 2)), 2 * g_bits + cfg.sum_bits + 1, True, "A12")
        flat = ~textured(a11, a12, a22, cfg)
        far = np.zeros(n, bool)
        active = ~flat
        for it in range(cfg.iters):
            k = np.flatnonzero(active)
            if len(k) == 0:
                break
            iters[k, lv] += 1
            r = tmpl[k] - sample(next_pyr[lv], q[k], cfg.win, cfg)
            b1 = fits((r * gx[k]).sum((1, 2)), g_bits + r_bits + cfg.sum_bits + 1, True, "b1")
            b2 = fits((r * gy[k]).sum((1, 2)), g_bits + r_bits + cfg.sum_bits + 1, True, "b2")
            sad[k] = fits(np.abs(r).sum((1, 2)), r_bits + cfg.sum_bits, False, "sad")
            d, good = solve(a11[k], a12[k], a22[k], b1, b2, cfg)
            flat[k[~good]] = True
            active[k[~good]] = False
            k, d, b1, b2 = k[good], d[good], b1[good], b2[good]
            q[k] += d
            if cfg.max_move is not None:
                out = (np.abs((q[k] >> f) - (start[k] >> f)) > cfg.max_move).any(1)
                far[k[out]] = True
                active[k[out]] = False
            active[k[(np.abs(d) <= cfg.eps).all(1)]] = False
            if trace is not None:
                for j, p in enumerate(k):
                    trace.append([int(v) for v in (p, lv, it, a11[p], a12[p], a22[p],
                                                   b1[j], b2[j], sad[p], *d[j], *q[p])])
        if lv:
            failed = flat | far
            q[failed] = start[failed]           # skip a level that failed

    limit = np.array(prev_pyr[0].shape[::-1]) - 1 - cfg.border
    inside = ((q >= cfg.border << f) & (q <= limit << f)).all(1)
    status[sad > cfg.sad_limit] = LOST_ERR      # lowest non-zero code wins
    status[~inside] = LOST_OOB
    status[far] = LOST_RANGE
    status[flat] = LOST_FLAT
    return q, status, sad, iters
