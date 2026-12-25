# Pyramid builder

**Job:** make half-size and quarter-size copies of each frame, so that a large motion becomes a small one.

- Model: `reference/models/pyramid.py`. Tests: `tests/test_pyramid.py`.
- In: 8-bit pixels, 752×480. Out: 8-bit pixels, 376×240 and 188×120.
- Blur with `[1 4 6 4 1]` in x and in y, add 128, shift right by 8, keep even rows and columns.
- Edges mirror without repeating the edge pixel.
- Widths: 12 bits after the row pass, 16 bits after the column pass.
- Must match OpenCV's `pyrDown` bit for bit.
