# Corner finder

**Job:** pick places worth tracking. At a corner the picture changes in every direction, so there is only one shift that makes two patches match.

- Model: `reference/models/corners.py`. Tests: `tests/test_corners.py`.
- In: full-size 8-bit pixels. Out: the best corner of each grid cell as x, y and score.
- Sobel slopes (11 bits), then 3×3 sums of `gx²`, `gx·gy`, `gy²`, shifted right by 8.
- Score: `(a + c − isqrt((a−c)² + 4b²)) >> 1`, 16 bits. This is the smaller eigenvalue, meaning the change in the weakest direction.
- A pixel must beat its 8 neighbours. Ties go to the earlier pixel in scan order.
- The grid is 16×10 cells of 47×48 pixels, with nothing closer than 16 pixels to the edge.
