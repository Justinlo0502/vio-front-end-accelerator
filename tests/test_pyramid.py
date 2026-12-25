import cv2
import numpy as np
import pytest

from conftest import noise, texture


@pytest.mark.parametrize("shape", [(480, 752), (240, 376), (31, 45), (5, 5)])
def test_matches_opencv_bit_for_bit(load, shape):
    pyr_down = load("pyramid").pyr_down
    img = noise(*shape, seed=1).astype(np.uint8)
    np.testing.assert_array_equal(pyr_down(img), cv2.pyrDown(img))


@pytest.mark.parametrize("value", [0, 1, 254, 255])
def test_flat_image_stays_flat(load, value):
    out = load("pyramid").pyr_down(np.full((48, 64), value, np.uint8))
    assert out.shape == (24, 32) and (out == value).all()


def test_sizes(load):
    pyr = load("pyramid").build_pyramid(texture(480, 752), 3)
    assert [p.shape for p in pyr] == [(480, 752), (240, 376), (120, 188)]
    assert all(p.dtype == np.uint8 for p in pyr)
