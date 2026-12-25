# Point tracker

**Job:** given a point in the old frame, find it in the new frame.

- Models: read `reference/models/lk_float.py` first, then `lk_fixed.py`, which defines the exact bits. Tests: `tests/test_lk.py`.
- In: both pyramids, a position (s11.6) and an optional starting guess (s11.6), for example from the gyro.
- Out: new position, status, sum of absolute differences, iterations per level.

For each level, smallest image first:

1. Cut a 17×17 patch around the old position, blending neighbouring pixels for the fractional part.
2. Take slopes with the Scharr filter `[3 10 3]`, and add up the 2×2 matrix A.
3. Skip the level if A shows too little texture. The test needs no square root.
4. Cut a 15×15 patch from the new frame at the current guess, subtract, and add up the vector b.
5. Solve `A·d = b`, move by d, and repeat from step 4 until d is at most 1/32 pixel.
6. Double the position and go to the next larger level.

| Status | Meaning |
|---|---|
| `LOST_FLAT` | not enough texture at full size |
| `LOST_RANGE` | moved more than 8 pixels at full size |
| `LOST_OOB` | ended within 8 pixels of the image edge |
| `LOST_ERR` | the patches still look different |

Pass `trace=[]` to `track()` to collect every sum and step for RTL debugging. `tests/golden/lk_fixed.json` freezes the output bits. After an agreed change to the arithmetic, run `python tests/test_lk.py` to rewrite it.
