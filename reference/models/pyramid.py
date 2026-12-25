"""Image pyramid: the same picture at full, half and quarter size.

Why: the point tracker can only follow motion of a few pixels. On the quarter-size
image a 20-pixel motion is only 5 pixels, so the tracker starts there and refines the
answer on the larger images.

Each step blurs with the 5x5 kernel [1 4 6 4 1]/16 in x and y, then keeps every second
pixel. Everything is integer with one final rounding, so the RTL can match it exactly.
It is also bit-identical to OpenCV's pyrDown (checked in tests/test_pyramid.py).
"""
import numpy as np

KERNEL = (1, 4, 6, 4, 1)


def _mirror(n):
    """Indices -2..n+1 with mirrored edges that do not repeat the edge pixel."""
    i = np.abs(np.arange(-2, n + 2))
    return np.where(i >= n, 2 * (n - 1) - i, i)


def pyr_down(img):
    """uint8 (H, W) -> uint8 (ceil(H/2), ceil(W/2))."""
    h, w = img.shape
    p = img.astype(np.int32)[:, _mirror(w)]
    row = sum(k * p[:, i:i + w:2] for i, k in enumerate(KERNEL))        # 12 bits
    row = row[_mirror(h)]
    total = sum(k * row[i:i + h:2] for i, k in enumerate(KERNEL))       # 16 bits
    return ((total + 128) >> 8).astype(np.uint8)


def build_pyramid(img, levels=3):
    pyr = [img]
    for _ in range(levels - 1):
        pyr.append(pyr_down(pyr[-1]))
    return pyr
