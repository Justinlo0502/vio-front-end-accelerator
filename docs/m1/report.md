# M1 report: tracking models on recorded video

The fixed-point tracker works on real video. Given the same points, it lands within 0.01 pixel (median) of OpenCV on slow flight and on fast flight.

On fast flight it keeps fewer points than OpenCV: 78% per frame against 84%. Starting each point where the gyro predicts it raises that to 86%. **I recommend adding gyro starts to the design.**

Every number here was measured with the software models, except those marked as estimates. Nothing has been through RTL or Quartus. `make data` and then `make m1` reproduce all of it, apart from the match-rejection row, which came from a one-off check.

## What was run

| Slice | EuRoC sequence | Frames | Length | Typical motion (median) |
|---|---|---|---|---|
| Easy | V1_01_easy | 100 to 699 | 30 s | 6 px per frame |
| Fast | V1_03_difficult | 900 to 1299 | 20 s | 16 px per frame |

All runs use up to 100 points, a 15×15 window, 3 pyramid levels and at most 10 iterations per level, unless a table says otherwise. A pyramid is the same picture at full, half and quarter size. The tracker starts on the smallest one, where a large motion is only a few pixels.

## Do the models agree with OpenCV?

All three trackers got the same starting points in every frame pair. Distances are between their answers, in pixels.

| Pair | Easy, median | Easy, 95% below | Fast, median | Fast, 95% below |
|---|---|---|---|---|
| Floating-point and OpenCV | 0.0001 | 0.006 | 0.0002 | 0.009 |
| Fixed-point and floating-point | 0.009 | 0.017 | 0.011 | 0.030 |
| Fixed-point and OpenCV | 0.009 | 0.017 | 0.011 | 0.031 |

The two trackers differ by more than half a pixel on 0.09% of points in the easy slice and 0.68% in the fast slice (fixed-point and OpenCV).

## How well does it track?

Here each tracker ran alone, kept its own points and replaced lost ones.

| Slice and tracker | Points kept per frame | Mean track life, frames | Distance from the allowed line, median px | More than 3 px off the line |
|---|---|---|---|---|
| Easy, fixed-point | 96.8% | 28 | 0.15 | 0.5% |
| Easy, OpenCV | 97.0% | 31 | 0.15 | 0.7% |
| Easy, fixed-point with gyro start | 97.8% | 42 | 0.15 | 0.2% |
| Fast, fixed-point | 78.3% | 4.6 | 0.18 | 3.3% |
| Fast, OpenCV | 83.9% | 6.2 | 0.20 | 4.8% |
| Fast, fixed-point with gyro start | 86.2% | 7.2 | 0.19 | 1.8% |

"The allowed line": EuRoC gives the true camera motion but not where each point should land. The motion does confine each point to a line in the next image, so the table shows the distance from that line. It can't see errors along the line.

Part of the fixed-point loss is by design. It drops points that end within 8 pixels of the image edge, or that move more than 8 pixels at one level, because the hardware fetches only a 32×32 patch. On the fast slice the 8-pixel limit alone ended 4,006 of 34,723 tracks. Some of those would have been lost anyway.

## What is the true pixel error?

To know the right answer exactly, I moved real EuRoC pictures by known amounts and added camera noise (2 grey levels). This covers 72 image pairs and 5,130 points.

| Motion | Right (within 1 px) | Wrong but reported as good | Median error of right points |
|---|---|---|---|
| 3 px | 99.9% | 0.1% | 0.037 px |
| 10 px | 92.7% | 2.4% | 0.074 px |
| 20 px | 71.8% | 4.0% | 0.109 px |

The weak spot is large motion, not number precision. The floating-point model gets 76.2% right at 20 px and has the same median errors to within 0.004 px.

## Do gyro starts help?

Most fast motion in the image comes from the camera turning, and the gyro measures turning. So the gyro can predict where each point will be, and the tracker only has to fix what is left. On the fast slice this cuts the median starting error from 16.1 px to 3.8 px.

Fast slice, fixed-point tracker, 12,529 scored corners:

| Levels | Max iterations | Right, normal start | Right, gyro start | Mean iterations per point, normal | Gyro |
|---|---|---|---|---|---|
| 3 | 10 | 82.3% | 94.5% | 11.1 | 7.7 |
| 3 | 5 | 79.1% | 94.6% | 9.6 | 7.5 |
| 2 | 5 | 42.1% | 92.6% | 7.8 | 5.9 |
| 2 | 3 | 33.7% | 90.0% | 5.6 | 5.1 |
| 1 | 10 | 14.9% | 80.3% | 5.8 | 5.1 |

- For motion above 30 px per frame, 3 levels and 10 iterations go from 32% right to 94%.
- With gyro starts, 2 levels and 5 iterations beat the full unseeded tracker. The worst case falls from 30 iterations per point to 10.
- On the easy slice, 3 levels and 10 iterations go from 97.4% to 99.5%.

**How this was scored.** With no true pixel positions, answers were compared with a much stronger OpenCV setup (21×21 window, 5 levels, 30 iterations), run from both starts and checked by tracking backwards and against the true camera motion. Corners that failed those checks were left out: 1.5% of the easy slice and 16% of the fast slice. The left-out corners are probably the hardest ones, so real rates will be lower for both methods.

**What it needs.** The gyro offset must be known; I took it from the calmest second of each recording. The camera-to-IMU calibration and matched timestamps are needed too. Our own camera and IMU will need all three. Gyro-aided tracking is a known idea, so the claim to make is about the hardware saving, not about inventing it.

## Fixed-point formats

"u8.4" means unsigned with 8 whole and 4 fraction bits; "s" adds a sign bit.

| Value | Format | Total bits | Why |
|---|---|---|---|
| Position | s11.6 | 18 | At 5 fraction bits error starts to rise; past 6 it falls by only about 0.001 px |
| Interpolated pixel | u8.4 | 12 | No gain from more; 0 bits costs 20% more error on dim, low-contrast pictures |
| Slope (gradient) | s7.3 | 11 | No measurable change from 1 to 5 bits; 3 is margin |
| Pixel difference | s8.4 | 13 | Exact |
| Matrix sums A11, A22 | u28 | 28 | Exact sum of 225 products |
| Matrix sum A12 | s28 | 29 | Exact |
| Vector sums b1, b2 | s30 | 31 | Exact |
| Sum of absolute differences | u20 | 20 | Exact |
| Solver inputs | 18 signed | 18 | Error is flat from 12 bits up; 18 fits one side of an 18-bit multiplier |

Tests push black-and-white worst-case pictures through the model, and it stops with an error if any value outgrows its width.

Median error of right points, in pixels, for whole sets of widths:

| Set | Position, pixel, slope fraction bits | With noise | No noise | Low contrast (25%), no noise |
|---|---|---|---|---|
| Floating-point | | 0.0616 | 0.0464 | 0.0519 |
| Wide (first proposal) | 8, 6, 5 | 0.0608 | 0.0454 | 0.0513 |
| **Chosen** | **6, 4, 3** | **0.0613** | **0.0466** | **0.0518** |
| Narrower | 5, 3, 2 | 0.0619 | 0.0498 | 0.0542 |
| 8-bit pixels | 6, 0, 0 | 0.0616 | 0.0474 | 0.0623 |

Other settings:

| Setting | Choice | Evidence |
|---|---|---|
| Iterations | 10 without gyro, 5 with | On the fast slice without gyro, 5 iterations give 79.1% right against 82.3% for 10. With gyro they give 94.6% against 94.5%. |
| Stop threshold | 1/32 px | Same accuracy as 1/128 px with fewer iterations |
| Move limit per level | 8 px | Costs 4.4 points of right answers on the fast slice without gyro, and none with it |
| Match rejection | mean difference above 12 grey levels | With known motion it kept 99.9% of right points and removed two thirds of wrong ones |
| 3×3 cleanup filter | leave off | No gain with noise (88.9% right against 88.6%, slightly higher error), and worse on low contrast (86.4% against 87.8%) |

## Cost

The model counts iterations. Cycles below are **estimates**: 225 cycles per iteration at one pixel per cycle, with no setup, solver or memory time.

| Run | Iterations per frame, mean | Worst frame | Worst frame, cycles (estimate) | Share of a 60 fps frame at 100 MHz |
|---|---|---|---|---|
| Easy, normal start | 840 | 1,686 | 379,000 | 23% |
| Fast, normal start | 1,038 | 2,059 | 463,000 | 28% |
| Fast, gyro start, 2 levels × 5 | 561 | 949 | 214,000 | 13% |

The kickoff figure of 6,750 cycles per point is right for 3 × 10 iterations of 225 pixels.

Memory traffic is also an **estimate**: 0.47 MB per frame to store the pyramid and 0.43 MB to fetch patches for 100 points (one 32×32 and one 18×18 patch per level). That is about 18 MB/s at 20 fps and 55 MB/s at 60 fps, before SDRAM overhead.

## Limits

- Two short slices from one room were used. Outdoor light, motion blur from our own camera and other scenes are untested.
- Position error against ground truth is not reported. It needs the software estimator, which comes later.
- Over 10 frames the median distance from the allowed line is about 1.3 px for every tracker, OpenCV included. That figure includes any calibration and ground-truth error, which I did not separate.
- Shi-Tomasi corners were used throughout. FAST was not measured.
- `cv2.warpAffine` was too coarse to make test images: it misplaced them by about 0.05 px, more than the tracker's own error. The known-motion test uses a quintic spline instead.

## Decisions for you

1. Accept the chosen formats, so that the RTL can start from them.
2. Accept gyro starts as part of the design.

EuRoC data: Burri et al., "The EuRoC micro aerial vehicle datasets", IJRR 2016. Its terms are "In Copyright - Non-Commercial Use Permitted", so the data and the overlay videos are not in this repo.
