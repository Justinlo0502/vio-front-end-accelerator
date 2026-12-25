# Why build this accelerator, and what to show

_Draft, 24 December 2026. Our tracker results come from the M1 software models on EuRoC video. Speed, power and size figures for our hardware are still targets or estimates._

## The short answer

**As first planned, this is a strong engineering project but not a new idea.** Tracking points with Lucas-Kanade on an FPGA has been published many times, including at our exact resolution. One recent project reports 912 fps on the same flight dataset we plan to use, and a camera-plus-IMU system has already been built on the DE1-SoC.

**It can still stand out in three ways:**

1. **Do more on the same cheap board.** The closest DE1-SoC project runs at 424×240 with a one-level pyramid at 19.7 fps. Our target is 752×480 with three levels, first at 20 fps and then at 60.
2. **Use the gyro to help the tracker, and measure exactly what that buys.** The idea exists already. On fast flight, the M1 models placed 92.6% of points correctly with the gyro and two pyramid levels, against 82.3% without it and three. The worst case is a third of the iterations.
3. **Make it checkable.** Anyone should be able to run the recorded data and see the RTL match the model bit for bit. Few of the projects below offer that.

**Recommended pitch, once the hardware exists:** "An open, bit-exact motion tracker on a student FPGA board that uses the gyro to keep tracking through fast turns, with less work per point."

## Why do this at all

A robot without GPS can work out its motion by watching how points in the video move. Finding and following those points (the "front end") is repetitive pixel arithmetic on every frame. The position calculation after it (the "back end") is smaller but more irregular, so it suits software.

Moving the front end into hardware gives a small robot three things:

- **Free processor time.** The ARM can run the position estimate instead of pixel loops.
- **Steady timing.** Fixed hardware can have a known worst-case time per frame, which a busy Linux processor cannot promise.
- **Less data to move.** A frame is 360,960 bytes. One hundred tracks at 16 bytes each would be about 1,600 bytes.

A close parallel shows the benefit is real. Researchers replaced a software front end with a camera chip that computes point motion itself. On a Raspberry Pi module, [image-to-position delay fell from 148 ms to 75 ms](https://arxiv.org/html/2406.13345). That also shows the competition: such chips can now be bought.

## How it compares

| Design | Hardware | What it does | Reported result | What it means for us |
| --- | --- | --- | --- | --- |
| [Navion](https://arxiv.org/pdf/1809.05780) (MIT, 2019) | Custom 65 nm chip | Whole system, stereo, 752×480, up to 200 points | 28–171 fps, 71 fps average tracking; about 2 mW at 20 fps | We cannot match its power or completeness |
| [Navion's FPGA forerunner](https://www.roboticsproceedings.org/rss13/p28.pdf) (2017) | Kintex-7, 771 DSPs | Whole system, stereo | 20 fps, 1.46 W | Uses about nine times our 87 DSP blocks |
| [Gong et al.](https://scholar.xjtu.edu.cn/en/publications/a-real-time-and-efficient-optical-flow-tracking-accelerator-on-fp/) (2023) | Zynq SoC | Multi-level Lucas-Kanade, 752×480 | 93 fps, 4.5× faster than an ARM CPU | **Closest match to our tracker, and faster than our target** |
| [Area-efficient tracker](https://www.mdpi.com/2079-9292/9/10/1591) (2020) | Virtex-7 | Shi-Tomasi and pyramid Lucas-Kanade, 640×480 | 417 fps, 25 DSPs, 108 mW | Very small and fast; we should not claim "smallest" |
| [Photometric tracker core](https://www.mdpi.com/1424-8220/22/19/7669) (2022) | Virtex UltraScale | IMU predicts where points will be; uses the MT9V034 camera | over 60 Hz, 0.683 W | **IMU-predicted tracking in hardware is not new** |
| [Ground-robot system](https://iopscience.iop.org/article/10.1088/1742-6596/1453/1/012091/pdf) (2020) | Zynq-7020 | Pyramid tracking in FPGA, position on ARM, 640×480 | 20 fps tracking, 7 Hz position | Same hardware/software split as ours |
| [RGB-D assisted system](https://pdfs.semanticscholar.org/7051/f533832100f4203d569d01b0f0ca0ec69dca.pdf) (2026) | **DE1-SoC** | OpenCL, one pyramid level, 424×240 | 19.7 fps; corners and flow use 85% of logic, 82% of DSPs | **The fairest direct comparison** |
| [Drone co-processor](https://www.researchgate.net/publication/354650132_An_efficient_FPGA-based_co-processor_for_sparse_optical_flow_calculation_in_drone_agents?channel=doi&linkId=61442b71f4a9f7651162ee46&showFulltext=true) (2021) | **DE1-SoC** | FAST and BRIEF matching, not Lucas-Kanade | 300 fps at 640×480 with 300 points; tested on generated images | Much faster than our target, using a simpler method |

These papers used different images, point counts and settings, so the rows are not a ranking.

### Open-source projects

| Project | What it offers | Gap |
| --- | --- | --- |
| [FPGA-Optical-Flow-Tracker](https://github.com/djdgctw/FPGA-Optical-Flow-Tracker) | **The strongest rival.** Three-level Lucas-Kanade on up to 150 selected points; reports 912 fps and 0.099 px error on EuRoC, on a KV260 board | FPGA source not released yet (promised once its paper is accepted); GPL-3.0; 247 DSPs, nearly three times our board's 87 |
| [dqiu1782-code/optical-flow-fpga](https://github.com/dqiu1782-code/optical-flow-fpga) | Pyramid Lucas-Kanade in Verilog, bit-exact against a fixed-point model, MIT licence | States it has not run on a board; computes motion for whole images |
| [rothej/optical-flow-fpga](https://github.com/rothej/optical-flow-fpga) | SystemVerilog Lucas-Kanade at 320×240, MIT licence | No pyramid in the RTL; reports 0.76 px for a true 2 px motion |
| [Vitis Vision](https://xilinx.github.io/Vitis_Libraries/vision/2021.2/denseLKpyrOF-bm.html) | Whole-image pyramid Lucas-Kanade | 12 fps at 1920×1080 on a data-centre card; built for AMD parts |
| [Intel's example](https://www.intel.com/content/www/us/en/support/programmable/support-resources/design-examples/horizontal/optical-flow.html) | OpenCL Lucas-Kanade for Cyclone V | No pyramid; whole-image |

I did not find an open RTL project that combines selected-point pyramid tracking, a full camera-to-tracks pipeline, bit-exact tests on real flight data and a working DE1-SoC build. The KV260 project could close part of that gap when its source is released. This is a gap in what I found, not proof that nobody has done it.

## Claims to avoid

- **"First" or "novel algorithm."** The table rules it out.
- **"Faster than a computer."** In a quick test, one 2.3 GHz server core tracked 100 points at 752×480 in about 1.5 ms with OpenCV (3 levels, 15×15 window, up to 10 iterations). Our planned tracker needs about 6.75 ms at 100 MHz for the same maximum work, before overhead. The fair opponent is the DE1-SoC's own ARM.
- **"Hundreds of times faster than the ARM."** Gong et al. report 4.5×. Expect a single-digit or low double-digit gain, and publish whatever we get.
- **"Low power like Navion."** An FPGA board cannot approach 2 mW. We should compare energy per frame with the ARM on the same board.

## What could make it stand out: let the gyro aim the tracker

Lucas-Kanade starts from a guess and improves it in small steps. It normally guesses "the point has not moved". During a fast turn every point jumps a long way, the guess is poor, and points are lost.

The gyro measures the turn directly. The ARM can use it to predict where each point went, and the hardware starts there. [IMU-aided tracking dates from 2009](https://www.cs.cmu.edu/~myung/IMU_KLT/) in CPU and GPU software. Navion, as far as I could find, uses its gyro to reject bad matches rather than to aim the tracker.

M1 tested this with the fixed-point model on two slices of real EuRoC flight:

| Points placed within 1 px of the reference | Easy flight | Fast flight |
| --- | --- | --- |
| No gyro, 3 levels, up to 10 iterations per level | 97.4% | 82.3% |
| **With gyro, 2 levels, up to 5 iterations per level** | 99.4% | **92.6%** |
| With gyro, 3 levels, up to 10 iterations per level | 99.5% | 94.5% |
| No gyro, 2 levels, up to 5 iterations per level | 81.5% | 42.1% |

On the fast slice this means:

- **More accuracy with a smaller worst case.** The limit falls from 30 iterations per point to 10. The average falls by less, from 11.1 to 5.9.
- **The gain is largest in fast turns.** Where points moved more than 30 px in one frame, correct points rose from 32% to 89% with two levels, and to 94% with three.
- **More points survive.** The full three-level tracker kept 86.2% of points per frame with the gyro and 78.3% without. OpenCV without the gyro kept 83.9%.

**Limits of this result.** The reference was a stronger OpenCV setup, not true positions. It could not score 16% of the fast corners, which were probably the hardest, so real rates will be lower for both methods. The gyro offset came from the calmest second of each recording. Both slices come from one room. At 60 fps points move less between frames, so the benefit should shrink. The method and full tables are in the M1 report, `docs/m1/report.md`.

The hardware needs one starting offset per point, which the architecture draft already includes.

A second, optional extra is a quality score with each track. The tracker already computes the numbers it needs. [One study](https://arxiv.org/pdf/2204.02256) used them to improve average rotation error by 10–19% on a driving dataset, leaving out one failed sequence. [Another](https://arxiv.org/pdf/2311.03722), using a different score, gained almost nothing on EuRoC. Treat this as an experiment, not a headline.

## The showcase demo

### Main demo: the same flight, two ways (recorded data, M4)

A laptop shows one EuRoC flight in two panes, both processed on the same DE1-SoC:

- **Left:** the ARM runs the tracker in software.
- **Right:** the FPGA runs it.

Points are drawn with short trails, green when tracked and red when lost. Under each pane are live figures: frames per second, delay, points kept, and ARM load. A light shows whether the FPGA's output matches the fixed-point model for every frame.

Then comes the moment people remember: **switch the gyro help off during a fast turn, and on again.** On the fast M1 slice, the gyro raised points kept per frame from 78.3% to 86.2%, so the difference should be visible.

EuRoC's [rights statement](https://www.research-collection.ethz.ch/entities/researchdata/bcaf173e-5dac-484b-bc37-faf97a594f1f) is "In Copyright - Non-Commercial Use Permitted". Keep the data out of the repo, credit the authors in any video, and do not use the footage commercially.

Frames load into the ARM's memory first, so storage and network speed do not affect the result. EuRoC was recorded at 20 fps. Playing it at 60 fps shows processing speed, but it is not the same as a 60 fps camera, and the screen should say so.

### What can be shown before then

| Milestone | Demo | Needs |
| --- | --- | --- |
| M1 (made) | Side-by-side overlay video, gyro help off and on | Laptop only |
| M2–M3 | The same video drawn from RTL simulation output, with the match light and a cycle count | Laptop only |
| M4 | The two-pane race above | DE1-SoC |
| M5 | Shake the camera by hand and draw the path on the laptop | Camera and IMU |

## The measurement behind each claim

| Claim we want to make | What must be measured | How it could fail |
| --- | --- | --- |
| Tracks accurately | Pixel difference from OpenCV on EuRoC; position error against true position later | Fixed-point rounding loses too much |
| Keeps points in fast turns | Points kept and track length, gyro help on and off, easy and fast slices | Blur or timing error dominates |
| Needs less work with the gyro | Pixel visits and cycles per frame at equal accuracy | Real motion is mostly not rotation |
| Faster than the ARM | Same algorithm, same frames, optimised ARM code using both cores and NEON | A weak software baseline would make this meaningless |
| Frees the processor | ARM load with the front end in software and in FPGA | Copying data uses up the saving |
| Steady timing | Median, 99th percentile and worst delay over a whole sequence | SDRAM delays vary |
| Does more than earlier DE1-SoC work | Resolution, levels, fps and Quartus resource report | It does not fit or misses timing |
| Uses less energy per frame | Board power at the supply, idle and running, for both versions | Board idle power hides the difference |
| RTL is correct | Zero mismatched bits, per block and end to end | Any mismatch fails |

"Pixel difference from OpenCV" shows agreement, not truth, because OpenCV also makes errors. EuRoC's true position data is the independent check. Synthetic images with known motion are another.

## Recommendation

1. Keep the current plan and block list.
2. Keep the per-point starting offset in the tracker design.
3. Make gyro help the headline, described as a measured saving in tracking work and never as an invention.
4. Make the DE1-SoC's ARM and the 2026 DE1-SoC paper the two main comparisons.
5. Say "inspired by Navion", never "better than Navion".

## Limits of this survey

- For Gong et al., I could read only the abstract. I read parts of some longer papers, and pulled figures from them with an automated reader, so check any figure against its paper before quoting it publicly.
