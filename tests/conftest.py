"""Shared test helpers. IMPL=reference (default) or IMPL=mine picks the code under test."""
import importlib
import os
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
IMPL = os.environ.get("IMPL", "reference")
if IMPL not in ("reference", "mine"):
    raise pytest.UsageError(f"IMPL must be 'reference' or 'mine', not {IMPL!r}")


@pytest.fixture(scope="session")
def load():
    """load("pyramid") imports models/pyramid.py from the chosen version."""
    def _load(name):
        if not (ROOT / IMPL / "models" / f"{name}.py").exists():
            pytest.skip(f"{IMPL}/models/{name}.py is not written yet")
        return importlib.import_module(f"{IMPL}.models.{name}")
    return _load


def noise(h, w, seed):
    """Repeatable random bytes from integer arithmetic only, the same on every machine."""
    v = np.arange(h * w, dtype=np.uint64) + np.uint64(seed * 1_000_003 + 1)
    for mul in (0xBF58476D1CE4E5B9, 0x94D049BB133111EB):
        v = (v ^ (v >> np.uint64(30))) * np.uint64(mul)
    return ((v ^ (v >> np.uint64(31))) & np.uint64(255)).astype(np.int64).reshape(h, w)


def texture(h, w, seed=0, blur=3):
    """A smooth random uint8 picture with detail at several sizes."""
    total = np.zeros((h, w), np.int64)
    for i, r in enumerate((blur, 3 * blur, 8 * blur)):
        v = noise(h + 6 * r, w + 6 * r, seed + i) << 8
        for _ in range(3):                                   # three box blurs ~ Gaussian
            for ax in (0, 1):
                c = np.cumsum(v, axis=ax)
                n = v.shape[ax]
                v = (np.take(c, range(2 * r, n), ax)
                     - np.take(c, range(0, n - 2 * r), ax)) // (2 * r)
        v = v[:h, :w]
        v = v - v.min()
        total += v * 85 // max(int(v.max()), 1)
    return total.astype(np.uint8)
