#!/usr/bin/env python3
"""Draw tracked points on the video. Run scripts/run_tracking.py first. Needs ffmpeg.

    python scripts/make_video.py             # writes out/m1/overlay_easy.mp4 and overlay_fast.mp4
    python scripts/make_video.py --preview   # one sheet of stills, out/m1/preview.png

The videos contain EuRoC pictures (non-commercial use only), so they stay out of git.
"""
import pickle
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "scripts")]
import cv2  # noqa: E402
import numpy as np  # noqa: E402

from euroc import Sequence  # noqa: E402
from run_tracking import SLICES  # noqa: E402

TRAIL = 12
W, H, TOP, BOTTOM = 752, 480, 44, 40
NEW, OLD = np.array([60, 160, 255.0]), np.array([210, 220, 40.0])       # BGR: orange to teal
INK, DIM = (240, 240, 240), (170, 170, 170)
VIDEOS = {
    "easy": [("fixed", "Fixed-point tracker, slow flight")],
    "fast": [("fixed", "Fast flight: start at the old position"),
             ("fixed_gyro", "Fast flight: start where the gyro predicts")],
}


def text(img, s, x, y, color=INK, scale=0.55):
    cv2.putText(img, s, (x, y), cv2.FONT_HERSHEY_SIMPLEX, scale, color, 1, cv2.LINE_AA)


class Panel:
    def __init__(self, slice_name, run, title):
        with (ROOT / f"out/m1/tracks_{slice_name}_{run}.pkl").open("rb") as f:
            self.tracks = [dict(zip(i.tolist(), p)) for i, p in pickle.load(f)]
        self.title, self.age, self.before, self.kept = title, {}, 0, 0

    def draw(self, i, grey):
        now = self.tracks[i]
        prev = self.tracks[i - 1] if i else {}
        self.age = {k: self.age.get(k, -1) + 1 for k in now}
        self.before += len(prev)
        self.kept += sum(k in now for k in prev)
        view = cv2.cvtColor((grey * 0.85).astype(np.uint8), cv2.COLOR_GRAY2BGR)
        big = cv2.resize(view, None, fx=2, fy=2, interpolation=cv2.INTER_LINEAR)
        for k in now:
            color = tuple(NEW + (OLD - NEW) * min(self.age[k] / 20, 1))
            path = [self.tracks[j][k] for j in range(max(0, i - TRAIL), i + 1) if k in self.tracks[j]]
            line = np.rint((np.array(path) * 2 + 1) * 16).astype(np.int32)
            cv2.polylines(big, [line.reshape(-1, 1, 2)], False, color, 2, cv2.LINE_AA, 4)
            cv2.circle(big, tuple(line[-1].tolist()), 5 * 16, color, -1, cv2.LINE_AA, 4)
        out = np.full((TOP + H + BOTTOM, W, 3), 24, np.uint8)
        out[TOP:TOP + H] = cv2.resize(big, (W, H), interpolation=cv2.INTER_AREA)
        text(out, self.title, 14, 28, scale=0.62)
        rate = 100 * self.kept / self.before if self.before else 100
        text(out, f"{len(now)} points    kept per frame so far {rate:.1f}%", 14, TOP + H + 26)
        return out


def frames(slice_name, wanted=None):
    seq = Sequence(*SLICES[slice_name])
    panels = [Panel(slice_name, *v) for v in VIDEOS[slice_name]]
    for i in range(len(seq)):
        img = seq.image(i)
        view = np.hstack([p.draw(i, img) for p in panels])
        text(view, f"{i / 20:4.1f} s", view.shape[1] - 74, TOP + H + 26, DIM)
        if wanted is None or i in wanted:
            yield view


def main():
    if "--preview" in sys.argv:
        easy = list(frames("easy", (0, 200, 400, 599)))
        fast = list(frames("fast", (20, 150, 260, 399)))
        rows = [np.hstack(easy[:2]), np.hstack(easy[2:]), *fast]
        sheet = cv2.resize(np.vstack(rows), None, fx=0.6, fy=0.6, interpolation=cv2.INTER_AREA)
        cv2.imwrite(str(ROOT / "out/m1/preview.png"), sheet)
        return
    for name in VIDEOS:
        out, enc = ROOT / f"out/m1/overlay_{name}.mp4", None
        for f in frames(name):
            if enc is None:
                enc = subprocess.Popen(
                    ["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
                     "-s", f"{f.shape[1]}x{f.shape[0]}", "-r", "20", "-i", "-", "-c:v", "libx264",
                     "-crf", "20", "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(out)],
                    stdin=subprocess.PIPE)
            enc.stdin.write(cv2.cvtColor(f, cv2.COLOR_BGR2RGB).tobytes())
        enc.stdin.close()
        if enc.wait():
            raise SystemExit("ffmpeg failed")
        print(out)


if __name__ == "__main__":
    main()
