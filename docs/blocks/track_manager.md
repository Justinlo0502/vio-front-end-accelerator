# Track manager

**Job:** give each point a lasting ID, drop lost points, and fill the gaps with new corners.

- Model: `reference/models/tracker.py`. Tests: `tests/test_tracker.py`.
- Each frame: track all live points, drop any whose status is not OK, then add corners until 100 are live.
- A new corner is only added in a grid cell that holds no live point, strongest first.
- IDs count up and are never reused.
- `predict` can supply starting positions, which is where gyro starts plug in.
