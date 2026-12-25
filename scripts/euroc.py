"""Read a EuRoC slice and turn its poses and gyro into image geometry."""
import re
from functools import cached_property
from pathlib import Path

import cv2
import numpy as np

DATA = Path(__file__).resolve().parents[1] / "data" / "euroc"


def quat_to_rot(q):
    w, x, y, z = np.moveaxis(np.asarray(q) / np.linalg.norm(q, axis=-1, keepdims=True), -1, 0)
    return np.stack([1 - 2 * (y * y + z * z), 2 * (x * y - w * z), 2 * (x * z + w * y),
                     2 * (x * y + w * z), 1 - 2 * (x * x + z * z), 2 * (y * z - w * x),
                     2 * (x * z - w * y), 2 * (y * z + w * x), 1 - 2 * (x * x + y * y)],
                    -1).reshape(np.shape(q)[:-1] + (3, 3))


def rows_of(path):
    return np.genfromtxt(path, delimiter=",", comments="#", dtype=np.float64)


def stamps_of(path):
    """Column 0 as exact integers: nanosecond stamps do not fit in a float64."""
    return np.array([int(r.split(",")[0]) for r in path.read_text().splitlines()
                     if r.strip() and r[0] != "#"], np.int64)


class Sequence:
    def __init__(self, name, start=0, count=None):
        self.dir = DATA / name
        self.name = name
        if not self.dir.exists():
            raise SystemExit(f"{self.dir} is missing. Run: python scripts/get_euroc.py {name}")
        names = [r.split(",")[1].strip() for r in
                 (self.dir / "cam0/data.csv").read_text().splitlines()[1:]]
        stamps = stamps_of(self.dir / "cam0/data.csv")
        have = [(t, self.dir / "cam0/data" / n) for t, n in zip(stamps, names)
                if (self.dir / "cam0/data" / n).exists()]
        have = have[start:None if count is None else start + count]
        self.t = np.array([h[0] for h in have], np.int64)
        self.paths = [h[1] for h in have]

        text = (self.dir / "cam0/sensor.yaml").read_text()
        nums = {k: np.array([float(x) for x in re.search(k + r":\s*\[([^\]]*)\]", text)[1].split(",")])
                for k in ("data", "intrinsics", "distortion_coefficients")}
        self.T_bc = nums["data"].reshape(4, 4)              # camera in body frame
        fu, fv, cu, cv = nums["intrinsics"]
        self.K = np.array([[fu, 0, cu], [0, fv, cv], [0, 0, 1]])
        self.dist = nums["distortion_coefficients"]

    def __len__(self):
        return len(self.t)

    def image(self, i):
        return cv2.imread(str(self.paths[i]), cv2.IMREAD_GRAYSCALE)

    def rays(self, pts):
        """Pixels -> normalised undistorted image coordinates."""
        if len(pts) == 0:
            return np.zeros((0, 2))
        crit = (cv2.TERM_CRITERIA_COUNT | cv2.TERM_CRITERIA_EPS, 40, 1e-9)
        return cv2.undistortPointsIter(np.asarray(pts, float).reshape(-1, 1, 2), self.K, self.dist,
                                       None, None, crit).reshape(-1, 2)

    def pixels(self, rays):
        p = np.c_[rays, np.ones(len(rays))]
        return cv2.projectPoints(p, np.zeros(3), np.zeros(3), self.K, self.dist)[0].reshape(-1, 2)

    # --- true motion -----------------------------------------------------------------
    @cached_property
    def _truth(self):
        p = self.dir / "state_groundtruth_estimate0/data.csv"
        return stamps_of(p), rows_of(p)

    def has_truth(self, i):
        t, _ = self._truth
        return t[0] <= self.t[i] <= t[-1]

    def camera_pose(self, i):
        """4x4 camera-to-world pose at frame i, from the nearest 200 Hz ground-truth sample."""
        t, g = self._truth
        j = int(np.abs(t - self.t[i]).argmin())
        T = np.eye(4)
        T[:3, :3], T[:3, 3] = quat_to_rot(g[j, 4:8]), g[j, 1:4]
        return T @ self.T_bc

    def epipolar_error(self, i, j, pi, pj):
        """Distance in pixels between tracked points and where the true motion allows them.

        The true camera motion between frames i and j confines each point to a line in frame
        j. This is how far the tracked point is from that line (Sampson distance). It cannot
        see errors along the line, so it is a check, not a full error measurement.
        """
        M = np.linalg.inv(self.camera_pose(j)) @ self.camera_pose(i)
        R, t = M[:3, :3], M[:3, 3]
        E = np.array([[0, -t[2], t[1]], [t[2], 0, -t[0]], [-t[1], t[0], 0]]) @ R
        a = np.c_[self.rays(pi), np.ones(len(pi))]
        b = np.c_[self.rays(pj), np.ones(len(pj))]
        l2, l1 = a @ E.T, b @ E
        d = np.abs((b * l2).sum(1)) / np.sqrt((l1[:, :2] ** 2).sum(1) + (l2[:, :2] ** 2).sum(1))
        return d * self.K[0, 0]

    # --- gyro ------------------------------------------------------------------------
    @cached_property
    def _imu(self):
        p = self.dir / "imu0/data.csv"
        return stamps_of(p), rows_of(p)[:, 1:4]

    def still_gyro_bias(self, seconds=1.0):
        """Gyro offset: the mean over the calmest second of the whole recording."""
        _, w = self._imu
        n = int(200 * seconds)
        parts = w[:len(w) // n * n].reshape(-1, n, 3)
        return parts[parts.std(1).sum(1).argmin()].mean(0)

    def gyro_rotation(self, i, bias):
        """Rotation taking camera-frame directions at frame i to frame i+1, from the gyro."""
        t, w = self._imu
        t0, t1 = self.t[i], self.t[i + 1]
        k = np.flatnonzero((t >= t0) & (t < t1))
        edges = np.append(t[k], t1)
        edges[0] = t0
        R = np.eye(3)
        for a, dt in zip(k, np.diff(edges) * 1e-9):
            rate = w[a:a + 2].mean(0) - bias
            R = R @ cv2.Rodrigues(rate * dt)[0]              # body(i+1) to body(i)
        Rbc = self.T_bc[:3, :3]
        return Rbc.T @ R.T @ Rbc

    def predict(self, i, pts, bias):
        """Where points of frame i would be in frame i+1 if the camera only rotated."""
        r = np.c_[self.rays(pts), np.ones(len(pts))] @ self.gyro_rotation(i, bias).T
        return self.pixels(r[:, :2] / r[:, 2:])
