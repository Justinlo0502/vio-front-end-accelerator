"""Track manager: gives points stable IDs, drops lost ones and refills empty grid cells."""
from dataclasses import dataclass, field

import numpy as np

from . import corners, lk_fixed, lk_float
from .pyramid import build_pyramid


class FixedBackend:
    name = "fixed"

    def __init__(self, cfg=lk_fixed.FixedConfig()):
        self.cfg = cfg
        self.levels = cfg.levels

    def track(self, prev, nxt, pts, guess=None):
        one = 1 << self.cfg.pos_f
        out, status, sad, it = lk_fixed.track(prev, nxt, self.quantise(pts), self.cfg,
                                              None if guess is None else self.quantise(guess))
        self.status = status
        return out / one, status == lk_fixed.OK, sad / 2 ** self.cfg.pix_f / self.cfg.win ** 2, it

    def quantise(self, p):
        return np.rint(np.asarray(p) * (1 << self.cfg.pos_f)).astype(np.int64)


class FloatBackend:
    name = "float"

    def __init__(self, cfg=lk_float.FloatConfig()):
        self.cfg = cfg
        self.levels = cfg.levels

    def track(self, prev, nxt, pts, guess=None):
        return lk_float.track(prev, nxt, pts, self.cfg, guess)


class OpenCVBackend:
    name = "opencv"

    def __init__(self, win=15, levels=3, iters=10, eps=1 / 32, min_eig=1e-4):
        self.levels = levels
        self.win, self.iters, self.eps, self.min_eig = win, iters, eps, min_eig

    def track(self, prev, nxt, pts, guess=None):
        import cv2
        p = np.asarray(pts, np.float32).reshape(-1, 1, 2)
        crit = (cv2.TERM_CRITERIA_COUNT | cv2.TERM_CRITERIA_EPS, self.iters, self.eps)
        g = p.copy() if guess is None else np.asarray(guess, np.float32).reshape(-1, 1, 2).copy()
        out, st, err = cv2.calcOpticalFlowPyrLK(
            prev[0], nxt[0], p, g, flags=cv2.OPTFLOW_USE_INITIAL_FLOW, winSize=(self.win, self.win),
            maxLevel=self.levels - 1, criteria=crit, minEigThreshold=self.min_eig)
        return (out.reshape(-1, 2).astype(float), st.ravel() > 0, err.ravel().astype(float),
                np.zeros((len(p), self.levels), int))


@dataclass
class FrameResult:
    ids: np.ndarray
    pts: np.ndarray
    tracked: int = 0            # points alive before this frame
    lost: int = 0
    added: int = 0
    iters: np.ndarray = field(default_factory=lambda: np.zeros((0, 3), int))


class Tracker:
    def __init__(self, backend, max_points=100, max_residual=12.0):
        """max_residual: mean grey-level difference above which a match is rejected."""
        self.backend, self.max_points, self.max_residual = backend, max_points, max_residual
        self.prev = None
        self.ids = np.zeros(0, int)
        self.pts = np.zeros((0, 2))
        self.next_id = 0

    def step(self, img, predict=None):
        """Track into a new frame. predict(points) may supply better starting positions,
        for example from the gyro; the default is to start where each point was."""
        pyr = build_pyramid(img, self.backend.levels)
        n = len(self.ids)
        iters = np.zeros((0, self.backend.levels), int)
        if n:
            pts, ok, res, iters = self.backend.track(
                self.prev, pyr, self.pts, None if predict is None else predict(self.pts))
            ok = ok & (res <= self.max_residual)
            self.ids, self.pts = self.ids[ok], pts[ok]
        lost = n - len(self.ids)
        added = self._refill(img)
        self.prev = pyr
        return FrameResult(self.ids.copy(), self.pts.copy(), n, lost, added, iters)

    def _refill(self, img):
        room = self.max_points - len(self.ids)
        if room <= 0:
            return 0
        x, y, _ = corners.best_per_cell(corners.shi_tomasi(img))
        used = set(zip(*(c.tolist() for c in corners.cell_of(self.pts[:, 0], self.pts[:, 1]))))
        free = [i for i, c in enumerate(zip(*(c.tolist() for c in corners.cell_of(x, y))))
                if c not in used][:room]
        self.pts = np.vstack([self.pts, np.stack([x[free], y[free]], 1).astype(float)])
        self.ids = np.append(self.ids, np.arange(self.next_id, self.next_id + len(free)))
        self.next_id += len(free)
        return len(free)
