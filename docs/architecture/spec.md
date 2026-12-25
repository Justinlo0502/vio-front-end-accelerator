# Architecture on one page

Status: M0 proposal, no RTL yet. All speed and bandwidth numbers here are paper estimates from [`budgets.py`](budgets.py), not measurements.

**What it does.** The FPGA finds about 100 distinctive points (corners) in a 752×480 greyscale video and follows each one from frame to frame. Software on the ARM or a laptop combines those tracks with the motion sensor to work out how the camera moved.

![System block diagram](system.svg)

**How a frame flows**

1. Pixels arrive from the camera, or from ARM memory during replay. Both sources produce the same stream, so nothing downstream knows the difference.
2. The image is lightly smoothed, then halved twice to make a three-level pyramid. Large motions look small in the smallest picture, so the tracker starts there and refines.
3. All three levels go to SDRAM. In parallel, `corner_detect` scores every pixel and `corner_grid` keeps the best corner in each of 160 cells, which spreads the points over the picture.
4. When the frame is complete, `track_mgr` sends each point to `lk_tracker`. The tracker fetches a small patch around the point from the previous frame and the new one, and shifts one over the other until they match (Lucas-Kanade optical flow).
5. Lost points are replaced by the best corners in cells that hold no point and are at least 16 pixels from any live point. Results go to a buffer that the ARM reads.

Frame N is stored while frame N−1 is tracked. SDRAM has four frame slots: previous, current, being written, and one spare. If tracking overruns, the newest frame is dropped and counted; the camera is never stalled.

**Main decisions**

| Decision | Reason |
|---|---|
| Shi-Tomasi corners, not FAST | Its score is the same quantity the tracker needs to be large, so the chosen points are the trackable ones. Navion uses it too. FAST is cheaper, but it streams no faster here. |
| 15×15 window, 3 levels, up to 10 iterations | Your targets. Levels and iterations are settable at run time. |
| One tracker, one pixel per cycle | Worst case fits 60 fps on paper. Start simple and widen it only if Quartus or M3 says so. |
| Patches in on-chip RAM split into 4 banks | Reading between pixels needs 4 neighbours every cycle. |
| Per-point seed input | Lets the gyro predict where each point went. Zero by default. |
| Outlier rejection (RANSAC) in software | Small job, once per frame. Navion does it in hardware. |
| One 100 MHz clock for logic and SDRAM | Only the camera clock needs a crossing. 100 MHz is a goal until Quartus confirms it. |

**Budget at 60 fps, 100 MHz (estimates)**

| Item | Estimate |
|---|---|
| Cycles available per point | 16,667 |
| Tracker, worst case | 9,057 computing + about 4,046 fetching = 13,103 (79%) |
| 100 points, worst case | 13.1 ms after the frame is stored |
| SDRAM time in use | 37% (frame writes 15%, patches 20%, refresh 1%) |

**Number formats (proposed):** pixels `u8`, positions `s11.8` (1/256 pixel), interpolated pixels `u8.6`, gradients 13 bits, sums exact, 18-bit normalised solve. Full definitions and block ports are in [`interfaces.md`](interfaces.md); tracker internals are in [`tracker.svg`](tracker.svg); the build order is in [`work-split.md`](work-split.md).
