# Interfaces and number formats

Status: the number formats are the ones measured in M1 (`docs/m1/report.md`), waiting for Justin's approval. The fixed-point model `reference/models/lk_fixed.py` is the final word on exact bits; if this file ever disagrees with it, the model wins and this file is wrong.
Resource and timing figures don't appear here because nothing has been through Quartus.

Notation: `uA.B` is unsigned with A integer and B fraction bits. `sA.B` adds a sign bit, so `s11.6` is 18 bits.
`rnd(v,n) = (v + 2^(n-1)) >> n` with an arithmetic shift (round half up). It is the only rounding function allowed.

## 1. Shared constants (`rtl/common/vio_pkg.sv`, mirrored in the Python model)

| Name | Value | Meaning |
|---|---|---|
| `IMG_W, IMG_H` | 752, 480 | level 0 size; level 1 is 376×240, level 2 is 188×120 |
| `LEVELS` | 3 | pyramid levels (the same picture at full, half and quarter size); `cfg_levels` sets how many the tracker uses, 1..3 |
| `N_PTS` | 100 | tracked points; slot index is 7 bits |
| `WIN` | 15 | tracking window, ±7 pixels around the point |
| `MAX_ITER` | 10 | per level; `cfg_max_iter` sets 1..10 at run time |
| `FRAC` | 6 | fraction bits of a position (1/64 pixel) |
| `CELL_W, CELL_H` | 47, 48 | corner grid: 16 × 10 = 160 equal cells |
| `N_SLOTS` | 4 | frame slots in SDRAM |

## 2. Stream rules (every valid/ready interface)

1. A transfer happens on a rising clock edge where `valid && ready`.
2. Once `valid` is high, it stays high and the payload stays stable until the transfer.
3. `valid` must not wait for `ready`. `ready` may depend on `valid`.
4. `rst_n` low clears `valid` on the next edge. A block may be reset in mid-frame and must restart cleanly on the next `sof`.

**Pixel stream** (`pix_*`): `valid, ready, data[7:0], sof, eol`. `sof` is high on the first pixel of a frame, `eol` on the last pixel of every line.
Frames have a fixed size, so the end of a frame is the `eol` of the last line. A `sof` anywhere else means the previous frame was cut short: drop it, raise `err_short_frame`, and start again.

**Frame sideband**: `frame_id[31:0]` and `ts_ns[63:0]`, stable from `sof` until the next `sof`. The timestamp is opaque nanoseconds, wide enough for EuRoC's own values.

These rules are one bindable assertion module, `stream_sva.sv`, used on every stream.

## 3. Block ports

All blocks use `clk` (100 MHz goal) and `rst_n`, except the pixel-clock side of `cam_capture`. Stream names below expand to the signals in section 2.

| Block | In | Out |
|---|---|---|
| `cam_capture` | `cam_pclk, cam_fv, cam_lv, cam_d[9:0]`, `now_ns[63:0]` | pixel stream + sideband, `err_overflow` |
| `frame_dma_rd` | `start, base_addr[31:0], ts_ns`, HPS DDR3 read master | the same pixel stream + sideband |
| `pyr_down` (two copies) | pixel stream W×H | pixel stream W/2×H/2 |
| `corner_detect` | pixel stream (level 0) | `corner {x[9:0], y[8:0], score[15:0]}` stream, `frame_done` |
| `corner_grid` | corner stream | best corner per cell: read port `cell[7:0] → {valid, x, y, score}`, two banks |
| `frame_writer` | three pixel streams, `wr_slot[1:0]` | memory client (write), `frame_stored` |
| `patch_fetch` | `patch_req` | `patch_word` stream, memory client (read) |
| `sdram_arb` | memory clients | one memory client |
| `sdram_ctrl` | one memory client | SDRAM pins (wrapper around an open-source controller) |
| `lk_tracker` | `trk_req` | `trk_rsp`, `patch_req` / `patch_word` |
| `track_mgr` | `frame_go`, corner cells, seed writes, `trk_rsp` | `trk_req`, result records |
| `frame_sched` | `frame_stored`, `track_done` | `wr_slot, prev_slot, cur_slot, frame_go`, `frames_dropped` |
| `imu_if` | SPI pins or ARM-written samples, `now_ns` | `imu {ts_ns[63:0], gyro 3×s16, accel 3×s16}` FIFO |
| `csr` | Avalon-MM slave from the ARM (32-bit) | configuration, counters, result and IMU read-back |

### Tracker request and response

`trk_req`: `slot[6:0]`, `x,y : s11.6` (position in the previous frame), `gx,gy : s11.6` (starting guess in the current frame).
The guess is `x,y` plus a per-point seed displacement, which is zero unless software supplies one (section 3a).

`trk_rsp`: `slot[6:0]`, `x,y : s11.6`, `status[2:0]`, `err[15:0]`, `iters[5:0]` (total over all levels), `A11, A22 : u28`, `A12 : s29` total bits (level 0 texture matrix, so software can work out how trustworthy a point is).

| Status | Name | Meaning |
|---|---|---|
| 0 | `OK` | tracked |
| 1 | `LOST_FLAT` | not enough texture at level 0 |
| 2 | `LOST_RANGE` | moved more than 8 pixels from the level 0 starting guess |
| 3 | `LOST_OOB` | ended outside x = 8..743, y = 8..471 (both ends allowed) |
| 4 | `LOST_ERR` | patch no longer looks like the original |

### 3a. Seeds: letting the gyro give the tracker a head start

When the camera rotates, every point shifts by an amount the gyro can predict. The ARM turns the gyro reading into one displacement per point and the tracker starts from there, so it has less distance left to search.

- `track_mgr` holds a seed table: 100 entries of `dx, dy : s11.6`, written by the ARM through `csr`. Each write carries the slot; the ARM knows each slot's position from the last results.
- After each frame's results, all seeds return to zero.
- `cfg_seed_mode = 0`: tracking starts as soon as the frame is stored. `cfg_seed_mode = 1`: tracking waits for the ARM to write `seed_commit` with the matching `frame_id`, or for `cfg_seed_timeout` cycles, then starts with zero seeds. Timeouts are counted.
- Points created in the last frame come back in the results before the seeds are due, so they can be seeded too.

The prediction needs the camera-to-IMU rotation and the lens calibration. EuRoC supplies both.

### Patch request

`patch_req`: `frame_slot[1:0], level[1:0], x0[11:0], y0[11:0]` (signed top-left), `kind` (0 = 18×18 template, 1 = 32×32 search).
`patch_word`: `data[15:0]` (two pixels, even column in the low byte), `last`. Rows arrive top to bottom. Each row starts at the even column at or below `x0`, so a row is 10 or 17 words, always.
Coordinates outside the image are clamped to the nearest edge pixel. The tracker never sees an image border.

### Memory client

`req_valid, req_ready, req_we, req_addr[24:0]` (16-bit words), `req_len[7:0]` (words − 1); `wvalid, wready, wdata[15:0]`; `rvalid, rdata[15:0], rlast`.
A burst never crosses a 1024-word SDRAM page. A client has one burst outstanding and must accept read data without stalling.
Priority: refresh, then `frame_writer` when its FIFO passes a high-water mark, then `patch_fetch`, then `frame_writer`.

### SDRAM layout

`byte_addr = {slot[1:0], line[9:0], x[9:0]}`, so every line has a 1024-byte stride and one slot is 1 MB. Level 0 starts at line 0, level 1 at line 480, level 2 at line 720. There are no multipliers in address generation.
One SDRAM page holds two image lines. Bank bits sit just above the column bits, so neighbouring line pairs are in different banks.

### Result record (8 × 32-bit words per slot)

| Word | Contents |
|---|---|
| 0 | `age[31:16]` frames alive, `track_id[15:0]` never reused until it wraps |
| 1 | `x`, s11.6 sign-extended to 32 bits |
| 2 | `y`, same |
| 3 | `err[31:16]`, `iters[13:8]`, `status[6:4]`, `is_new[1]`, `valid[0]` |
| 4, 5, 6 | `A11`, `A12` (sign-extended), `A22` at level 0 |
| 7 | reserved, reads zero |

A lost point is reported once with its status, and its slot is then refilled. Results sit in a two-bank buffer with `frame_id` and `ts_ns`; the ARM reads one bank while the other fills.

## 4. Number formats, stage by stage

### Pyramid
- There is no cleanup filter. M1 found no gain from the 3×3 smoothing in the plan, and a loss on low contrast. It would be a pixel stream in and out, so it can be added later without changing other blocks.
- Filter: 5×5 kernel `[1 4 6 4 1]ᵀ[1 4 6 4 1]`, `u8 = rnd(sum,8)`, keep even rows and columns.
- It mirrors at image borders without repeating the edge pixel (OpenCV's `BORDER_REFLECT_101`).

### Corner score (Shi-Tomasi)
- 3×3 Sobel gradients, 11 bits signed, maximum ±1020. Pixels outside the image repeat the edge.
- Sums of `gx², gy², gx·gy` over 3×3, counting gradients outside the image as zero. Shift right by 8 to `a, c : u16` and `b : s17`.
- `score = (a + c − isqrt((a−c)² + 4b²)) >> 1`, `u16`, with `isqrt` rounding down and negative results set to 0.
- Keep a pixel if it is above the four neighbours already seen and at least equal to the four still to come. Ignore pixels within 16 of the image edge.
- Keep the best per cell if its score is at least `cfg_min_score` (default 30). The first in scan order wins a tie.

### Refill
After a frame is tracked, take cells in order of score, strongest first, with ties in cell order. Skip a cell that already holds a live point. Give each corner the next track ID and the lowest free slot, until 100 points are live.

### Tracker, for each level L = 2, 1, 0

| Quantity | Format | Bits | How it is formed |
|---|---|---|---|
| position | s11.6 | 18 | the first level used starts at `rnd(guess, L)`; going down a level doubles it. The template position is `rnd(level 0 position, L)` at every level. |
| bilinear weight | u1.12 | 13 | exact products of the 6-bit fractions, no rounding |
| interpolated pixel `I`, `J` | u8.4 | 12 | `rnd(Σ weight·pixel, 8)` |
| template gradient `gx, gy` | s7.3 | 11 | Scharr `[3 10 3]` on the 17×17 interpolated patch, `rnd(·, 6)`; one unit = 1/8 grey level per pixel |
| `A11, A22` | unsigned | 28 | exact sum over 225 pixels |
| `A12` | signed | 29 | exact sum |
| residual `r = I − J` | s8.4 | 13 | exact |
| `b1, b2` = Σ r·gx, Σ r·gy | signed | 31 | exact sum |
| `sad` = Σ abs(r) | unsigned | 20 | exact; reported as `err = sad >> 4`, which fits 16 bits |

Interpolating first and then taking the gradient gives the same answer as OpenCV's order (gradient first, then interpolate) apart from rounding, because both are linear. It saves two interpolators.

**Texture test.** The 2×2 matrix A must have a smallest eigenvalue of at least `τ`, tested without a square root:
`A11 + A22 ≥ 2τ` and `(A11−τ)(A22−τ) ≥ A12²`. Default `τ = 1474`, which is OpenCV's default `minEigThreshold = 1e-4` in these units.

**Solve.** `msb(v)` is the index of the highest set bit.
```
sh   = max(0, msb(max(A11,A22)) - 16)          a11,a12,a22 = A >> sh      (18-bit signed)
sb   = max(0, msb(max(|b1|,|b2|)) - 16)        β1,β2       = b >> sb      (18-bit signed)
det  = a11*a22 - a12*a12                        det <= 0 → treat as flat
nx   = a22*β1 - a12*β2                          ny = a11*β2 - a12*β1
e    = sb - sh + 5
d    = sign(n) * min( floor(|n|*2^max(e,0) / (det*2^max(-e,0))), 511 )    (1/64 pixel)
```
The step is limited to just under 8 pixels, so the quotient has 9 magnitude bits and a serial divider needs about ten cycles.
The `+5` converts units: 6 position fraction bits, plus 3 gradient bits, minus 4 pixel bits.

**Loop.**
```
repeat up to MAX_ITER times:
    compute r, b, sad at q        solve d        q = q + d
    if the integer part of q is more than 8 from its level start: range failure
    if |dx| <= eps and |dy| <= eps: stop         (eps = 2, i.e. 1/32 pixel)
```
- Flat or range failure at levels 2 and 1: go back to that level's starting guess and carry on to the next level.
- At level 0 the same failures end the track. `LOST_ERR` means the last pass had `sad > cfg_max_sad`, default 43200 (a mean difference of 12 grey levels).
- `sad` comes from the last residual pass that ran, at whichever level that was. A point that is flat at level 0 therefore reports the level 1 value.
- If several conditions apply, the lowest non-zero status code wins.

### What M1 settled
- The narrower widths above cost about 0.001 pixel against the wider first proposal.
- Edge clamping, the 8-pixel limit and 10 iterations stay. The limit costs right answers on fast motion without seeds, and none with gyro seeds.
- Seeds help enough to be part of the design, if Justin agrees. With seeds, `cfg_levels = 2` and `cfg_max_iter = 5` is the recommended setting. The third level stays in hardware for running without seeds.
- Not measured: FAST corners, and a backward check.

## 5. Boundaries where the fixed-point model should dump test vectors
`pyr_down` out for both levels, corner stream, corner grid, `trk_req`/`trk_rsp`. Inside the tracker: interpolated patches, `A11 A12 A22`, then per iteration `b1 b2 sad dx dy q`.
