#!/usr/bin/env python3
"""Paper budgets for the tracking accelerator. ESTIMATES from arithmetic, not measurements.
Run: python3 budgets.py"""
W, H, LV, N, WIN, IT = 752, 480, 3, 100, 15, 10
CLK = 100e6
MARGIN = 8                    # search margin each side, pixels
OVH = 8                       # assumed SDRAM cycles lost per burst (precharge+activate+CAS)
BURST = 94                    # frame-writer burst, words
PIPE_T, SETUP, PIPE_I, SOLVE = 20, 60, 15, 25   # assumed pipeline/solver latencies, cycles
CONTENTION = 1.20             # assumed slow-down of fetches when frame writes compete

px = W * H
print(f"frame                 {px} px = {px*8/1e6:.3f} Mbit")
print(f"M10K blocks for 1 frame, 1Kx8   {-(-px//1024)} of 397")
print(f"M10K blocks, 5 px packed x40    {-(-(-(-px//5))//256)} of 397")
pyr = sum((W >> l) * (H >> l) for l in range(LV))
print(f"pyramid               {pyr} bytes/frame = {pyr/px:.4f} x level 0")
print(f"Navion-style 26b/4x4  1 pyramid = {pyr/16*26/1e6:.3f} Mbit, 3 = {3*pyr/16*26/1e6:.3f} Mbit")

tmpl = (WIN + 2) ** 2 + PIPE_T
it = WIN * WIN + PIPE_I + SOLVE
compute = LV * (tmpl + SETUP + IT * it)
S, T = WIN + 1 + 2 * MARGIN, WIN + 3   # search and template patch side: 32, 18
sw, tw = S // 2 + 1, T // 2 + 1        # words per row when unaligned
fetch = LV * (S * (sw + OVH) + T * (tw + OVH))
print(f"\nkickoff figure        {LV*IT*WIN*WIN} cycles (iterations only)")
print(f"compute worst case    {compute} cycles/point (template {tmpl}, iteration {it})")
print(f"fetch, alone          {fetch} cycles/point; with contention {fetch*CONTENTION:.0f}")
tot = compute + fetch * CONTENTION
for fps in (20, 60):
    b = CLK / fps / N
    print(f"{fps} fps budget {b:8.0f} cycles/point -> worst case uses {100*tot/b:.0f}%")
print(f"100 points worst case {tot*N/CLK*1e3:.1f} ms")
typ = LV * (tmpl + SETUP + 4 * it) + fetch * CONTENTION
print(f"if 4 iterations/level {typ:.0f} cycles/point, {typ*N/CLK*1e3:.1f} ms")

for fps in (20, 60):
    wr_w = pyr / 2; wr = wr_w + wr_w / BURST * OVH
    rd = fetch * N
    ref = 8192 / 0.064 / fps * 10
    per = CLK / fps
    print(f"SDRAM {fps} fps: write {100*wr/per:.1f}% patches {100*rd/per:.1f}% refresh {100*ref/per:.1f}%"
          f" total {100*(wr+rd+ref)/per:.1f}%;  data {pyr*fps/1e6:.1f} + "
          f"{LV*N*fps*2*(S*sw+T*tw)/1e6:.1f} MB/s of 200 peak")

print("\nworst-case widths")
g = 16 * 255
import math
def s(v): return math.floor(math.log2(v)) + 2
print("gradient", g, "signed bits", s(g))
print("G diag max", g*g*WIN*WIN, "signed bits", s(g*g*WIN*WIN))
print("b max", g*255*64*WIN*WIN, "signed bits", s(g*255*64*WIN*WIN))
print("residual sum max", 255*64*WIN*WIN, "unsigned bits", s(255*64*WIN*WIN)-1)
print("camera: ", 444154/26.66e6*1e3, "ms/frame;", 1/(444154/26.66e6), "fps")
