# VIO front-end accelerator

A camera motion-tracking accelerator for the Terasic DE1-SoC (Cyclone V 5CSEMA5F31C6).
The FPGA finds and tracks points in the video. Software turns those tracks and IMU data
into a position. Inspired by [MIT's Navion chip](https://arxiv.org/abs/1809.05780).

**Status:** the software models come first (milestones M0 and M1). There is no RTL yet, and
no synthesis, timing or resource results.
