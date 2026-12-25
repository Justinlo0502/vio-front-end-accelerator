import cv2
import numpy as np
import pytest

from conftest import noise, texture


@pytest.fixture
def corners(load):
    return load("corners")


def test_score_matches_opencv(corners):
    img = texture(480, 752, seed=3)
    ours = corners.shi_tomasi(img)[4:-4, 4:-4]
    # OpenCV scales Sobel by 1/(4*3*255) for uint8 input, so undo that, then our >> 8
    cv = cv2.cornerMinEigenVal(img, 3, ksize=3)[4:-4, 4:-4] * (4 * 3 * 255.0) ** 2 / 256
    assert np.abs(ours - cv).max() <= 3         # rounding only


@pytest.mark.parametrize("seed", [1, 2])
def test_score_fits_16_bits(corners, seed):
    img = np.where(noise(96, 128, seed) > 127, 255, 0).astype(np.uint8)
    img[40:60, 40:60] = 0
    img[50:60, 50:60] = 255
    s = corners.shi_tomasi(img)
    assert s.min() >= 0 and s.max() < 1 << 16


def test_flat_and_edges_have_no_corners(corners):
    img = np.full((480, 752), 90, np.uint8)
    assert len(corners.best_per_cell(corners.shi_tomasi(img))[0]) == 0
    img[:, 300:] = 200                          # one long straight edge
    assert len(corners.best_per_cell(corners.shi_tomasi(img))[0]) == 0


def test_finds_a_square_corner(corners):
    img = np.full((480, 752), 50, np.uint8)
    img[100:140, 200:240] = 200
    x, y, _ = corners.best_per_cell(corners.shi_tomasi(img))
    for cx, cy in ((200, 100), (239, 100), (200, 139), (239, 139)):
        assert (np.hypot(x - cx, y - cy) <= 2).any() or \
            any(corners.cell_of(cx, cy) == corners.cell_of(px, py) for px, py in zip(x, y))


def test_one_corner_per_cell_and_away_from_border(corners):
    x, y, s = corners.best_per_cell(corners.shi_tomasi(texture(480, 752, seed=5, blur=1)))
    cells = list(zip(*corners.cell_of(x, y)))
    assert len(cells) == len(set(cells)) > 80
    b = corners.BORDER
    assert x.min() >= b and x.max() < 752 - b and y.min() >= b and y.max() < 480 - b
    assert (np.diff(s) <= 0).all()


def test_tie_goes_to_the_earlier_pixel(corners):
    s = np.zeros((480, 752), np.int64)
    s[30, 30:33] = 500
    x, y, _ = corners.best_per_cell(s)
    assert (x.tolist(), y.tolist()) == ([30], [30])
