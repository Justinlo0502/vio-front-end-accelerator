# Review of the kickoff plan

Source for Navion figures: [arXiv 1809.05780](https://arxiv.org/abs/1809.05780). Estimates come from `budgets.py`.

## Budget checks

| Claim in the plan | Verdict |
|---|---|
| One frame is about 2.9 Mbit | Correct: 2.888 Mbit. |
| Block RAM can hold one frame, not two | True, but too tight to use. The 4,450 Kbit total is 3,970 Kbit of M10K blocks plus 480 Kbit of small MLAB memory. One frame stored a byte wide takes 353 of the 397 M10K blocks. |
| Previous frames must live in SDRAM | True for uncompressed frames. Navion compresses 4×4 pixel blocks to 26 bits; three whole pyramids would then need about 2.3 Mbit. See "Alternative" below. |
| 1.67 million cycles per frame, 16,700 per point | Correct at 60 fps, 100 MHz and 100 points. |
| About 6,750 cycles per point plus overhead | Correct for the iterations alone. Overhead roughly doubles it: preparing the template, solving, and fetching from SDRAM bring the worst case to about 13,100, or 79% of the budget. |
| One pixel per cycle | Only if four neighbouring pixels can be read every cycle, because positions fall between pixels. The patch RAM needs four banks. |

## What I would change

1. **Two blocks were missing.** `frame_dma_rd` brings recorded frames from ARM memory for M4, and `frame_sched` decides which SDRAM slot holds which frame.
2. **Write our own small SDRAM controller.** Of the two open-source ones checked, [core_sdram_axi4](https://github.com/ultraembedded/core_sdram_axi4) is GPL-3.0, which would put GPL terms on the combined design when it is distributed. [sdram-fpga](https://github.com/nullobject/sdram-fpga) is MIT but written in VHDL, which Verilator cannot simulate.
3. **Outlier rejection was not in the plan.** Some tracks will be wrong but look right. Navion removes them with RANSAC. Do this in software, before the position filter.
4. **The hard part of M5 is calibration, not Verilog.** Position from one camera needs the lens parameters, the camera-to-IMU rotation and offset, and a known time offset. The camera timestamp should mean mid-exposure. One camera also cannot tell scale without enough motion for the IMU to sense. Live point tracking stays the safe M5 result.
5. **At 60 fps the tracker has about 21% spare on paper.** A backward check (tracking each point back to test it) would not fit in the worst case. It would at 20 fps.
6. **The M4 comparison needs a strong baseline.** Compare against OpenCV built with the ARM's vector instructions as well as our own C++ model, on one core and two.

## How this compares with Navion

Navion tracks up to 200 points with up to 30 iterations per level, handles stereo, and does the position estimate on the chip with 854 kB of memory. Ours does up to 100 points, 10 iterations, one camera, and leaves the estimate to software. It should not be described as matching Navion.

## Alternative considered: no external frame memory

Using Navion's compression, all frames could sit in on-chip RAM. That would remove the SDRAM path. Navion reports about 6% more position error from cutting pixels to 5 bits. It would also use more than half of the block RAM and make every patch read decompress. Keep SDRAM for now, and test compression in the software model if there is time after M1.

## After M1

- The 3×3 cleanup filter gave no gain, so I left `img_clean` out of the design. This drops one item from the kickoff block list.
- Gyro starts are worth building in. They also cut the hardware's work, because 2 levels and 5 iterations are then enough.
