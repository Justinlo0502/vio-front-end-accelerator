import numpy as np
import pytest

from conftest import texture


@pytest.fixture
def tracker(load):
    for name in ("pyramid", "corners", "lk_float", "lk_fixed"):
        load(name)                          # skip unless every part exists
    return load("tracker")


def test_ids_are_stable_and_lost_points_are_replaced(tracker):
    big = texture(560, 832, 3, blur=1)
    view = lambda k: big[40 + k:520 + k, 40 + 2 * k:792 + 2 * k]      # noqa: E731
    t = tracker.Tracker(tracker.FixedBackend())
    first = t.step(view(0))
    assert len(first.ids) == 100 and first.added == 100
    seen, last = set(first.ids.tolist()), first
    for k in range(1, 12):
        r = t.step(view(k))
        both, a, b = np.intersect1d(last.ids, r.ids, return_indices=True)
        assert len(both) >= 80
        move = r.pts[b] - last.pts[a]
        assert np.abs(np.median(move, axis=0) - (-2, -1)).max() < 0.02
        new = set(r.ids.tolist()) - set(last.ids.tolist())
        assert not new & seen                                          # IDs never come back
        seen |= new
        assert len(set(r.ids.tolist())) == len(r.ids) <= 100
        last = r


def test_recovers_after_a_blank_frame(tracker):
    img = texture(480, 752, 3, blur=1)
    t = tracker.Tracker(tracker.FixedBackend())
    t.step(img)
    blank = t.step(np.zeros_like(img))
    assert len(blank.ids) == 0
    assert len(t.step(img).ids) == 100


def test_prediction_is_used(tracker):
    big = texture(560, 832, 3, blur=1)
    t = tracker.Tracker(tracker.FixedBackend())
    t.step(big[40:520, 40:792])
    jump = big[10:490, 0:752]                                          # moves by (+40, +30)
    r = t.step(jump, lambda p: p + (38, 31))
    assert 1 - r.lost / r.tracked > 0.75
