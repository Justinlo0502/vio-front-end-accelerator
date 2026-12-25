# Interfaces and number formats

Status: **proposal**. The M1 results confirm or change the number formats. Interface shapes are meant to be stable.
The model's first draft uses 6 position fraction bits, u8.4 pixels, s7.3 gradients and one reciprocal per level instead of a divide per step. The M1 sweeps decide between the two sets, and this file then records the winner.
Resource and timing figures don't appear here because nothing has been through Quartus.

Notation: `uA.B` is unsigned with A integer and B fraction bits. `sA.B` adds a sign bit, so `s11.8` is 20 bits.
`rnd(v,n) = (v + 2^(n-1)) >> n` with an arithmetic shift (round half up). It is the only rounding function allowed.

## 1. Shared constants (`rtl/common/vio_pkg.sv`, mirrored in the Python model)

| Name | Value | Meaning |
|---|---|---|
| `IMG_W, IMG_H` | 752, 480 | level 0 size; level 1 is 376×240, level 2 is 188×120 |
| `LEVELS` | 3 | pyramid levels (the same picture at full, half and quarter size); `cfg_levels` sets how many the tracker uses, 1..3 |
| `N_PTS` | 100 | tracked points; slot index is 7 bits |
| `WIN` | 15 | tracking window, ±7 pixels around the point |
| `MAX_ITER` | 10 | per level; `cfg_max_iter` sets 1..10 at run time |
| `FRAC` | 8 | fraction bits of a position (1/256 pixel) |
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
| `img_clean` | pixel stream, `bypass` | pixel stream |
| `pyr_down` (two copies) | pixel stream W×H | pixel stream W/2×H/2 |
| `corner_detect` | pixel stream (level 0, cleaned) | `corner {x[9:0], y[8:0], score[15:0]}` stream, `frame_done` |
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

`trk_req`: `slot[6:0]`, `x,y : s11.8` (position in the previous frame), `gx,gy : s11.8` (starting guess in the current frame).
The guess is `x,y` plus a per-point seed displacement, which is zero unless software supplies one (section 3a).

`trk_rsp`: `slot[6:0]`, `x,y : s11.8`, `status[2:0]`, `err[15:0]`, `iters[5:0]` (total over all levels), `A11, A22 : u32`, `A12 : s33` (level 0 texture matrix, so software can work out how trustworthy a point is).

| Status | Name | Meaning |
|---|---|---|
| 0 | `OK` | tracked |
| 1 | `LOST_FLAT` | not enough texture at level 0 |
| 2 | `LOST_RANGE` | moved more than 8 pixels from the level 0 starting guess |
| 3 | `LOST_OOB` | ended within 8 pixels of the image border, or outside |
| 4 | `LOST_ERR` | patch no longer looks like the original |

### 3a. Seeds: letting the gyro give the tracker a head start

When the camera rotates, every point shifts by an amount the gyro can predict. The ARM turns the gyro reading into one displacement per point and the tracker starts from there, so it has less distance left to search.

- `track_mgr` holds a seed table: 100 entries of `dx, dy : s11.8`, written by the ARM through `csr`. Each write carries the slot; the ARM knows each slot's position from the last results.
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
| 1 | `x`, s11.8 sign-extended to 32 bits |
| 2 | `y`, same |
| 3 | `err[31:16]`, `iters[13:8]`, `status[6:4]`, `is_new[1]`, `valid[0]` |
| 4, 5, 6 | `A11`, `A12` (saturated to s32), `A22` at level 0 |
| 7 | reserved, reads zero |

A lost point is reported once with its status, and its slot is then refilled. Results sit in a two-bank buffer with `frame_id` and `ts_ns`; the ARM reads one bank while the other fills.

## 4. Number formats, stage by stage

### Image cleanup and pyramid
- Cleanup: 3×3 kernel `[1 2 1]ᵀ[1 2 1]`, `u8 = rnd(sum,4)`. Can be bypassed.
- Pyramid: 5×5 kernel `[1 4 6 4 1]ᵀ[1 4 6 4 1]`, `u8 = rnd(sum,8)`, keep even rows and columns.
- Both mirror at image borders without repeating the edge pixel (OpenCV's `BORDER_REFLECT_101`).

### Corner score (Shi-Tomasi)
- 3×3 Sobel gradients: `s10.0` (11 bits, maximum ±1020).
- Sums of `gx², gy², gx·gy` over 3×3: `u24`, `u24`, `s25` total bits. Shift right by 8 to `a, c : u16` and `b : s17`.
- `score = (a + c − isqrt((a−c)² + 4b²)) >> 1`, `u16`, with `isqrt` rounding down.
- Keep a pixel if its score beats the 3×3 neighbours (strictly for the four already seen, ≥ for the four still to come) and exceeds `cfg_min_score`. Then keep the best per cell; the first in scan order wins a tie.

### Tracker, for each level L = 2, 1, 0

| Quantity | Format | Bits | How it is formed |
|---|---|---|---|
| position | s11.8 | 20 | level L start = `rnd(level0, L)`; going down a level doubles it |
| bilinear weight | u1.16 | 17 | exact products of the 8-bit fractions, no rounding |
| interpolated pixel `I`, `J` | u8.6 | 14 | `rnd(Σ weight·pixel, 10)` |
| template gradient `gx, gy` | s12.0 | 13 | Scharr `[3 10 3]` on the 17×17 interpolated patch, `rnd(·, 6)`; one unit = 1/32 grey level per pixel |
| `A11, A22` | u32.0 | 32 | exact sum over 225 pixels, maximum 3,745,440,000 |
| `A12` | s32.0 | 33 | exact sum |
| residual `r = I − J` | s8.6 | 15 | exact |
| `b1, b2` = Σ r·gx, Σ r·gy | s34 | 35 | exact sum, magnitude below 1.50 × 10¹⁰ |
| `sad` = Σ abs(r) | u22 | 22 | exact; reported as `err = sad >> 6` |

Interpolating first and then taking the gradient gives the same answer as OpenCV's order (gradient first, then interpolate) apart from rounding, because both are linear. It saves two interpolators.

**Texture test.** The 2×2 matrix A must have a smallest eigenvalue of at least `τ`, tested without a square root:
`A11 + A22 ≥ 2τ` and `(A11−τ)(A22−τ) ≥ A12²`. Default `τ = 23593`, which equals OpenCV's default `minEigThreshold = 1e-4` in these units (1e-4 × 2²⁰ × 225).

**Solve.** `msb(v)` is the index of the highest set bit.
```
sh   = max(0, msb(max(A11,A22)) - 16)          a11,a12,a22 = A >> sh      (18-bit signed)
sb   = max(0, msb(max(|b1|,|b2|)) - 16)        β1,β2       = b >> sb      (18-bit signed)
det  = a11*a22 - a12*a12                        det <= 0 → treat as flat
nx   = a22*β1 - a12*β2                          ny = a11*β2 - a12*β1
e    = sb - sh + 7
d    = sign(n) * min( floor(|n|*2^max(e,0) / (det*2^max(-e,0))), 2047 )   (1/256 pixel)
```
The step is limited to just under 8 pixels, so the quotient has 11 magnitude bits and a serial divider needs about a dozen cycles.
The `+7` is the unit conversion: 8 fraction bits, minus 1 because r has 64 units per grey level and the gradient has 32.

**Loop.**
```
repeat up to MAX_ITER times:
    compute r, b, sad at q        solve d        q = q + d
    if the integer part of q is more than 8 from its level start: range failure
    if |dx| <= eps and |dy| <= eps: stop         (eps = 8, i.e. 1/32 pixel)
```
- Flat or range failure at levels 2 and 1: go back to that level's starting guess and carry on to the next level.
- At level 0 the same failures end the track. `LOST_ERR` compares `sad` of the last pass with `cfg_max_sad`.
- If several conditions apply, the lowest non-zero status code wins.

The equations above were checked with a throwaway script on 60 synthetic smooth-texture shifts of up to 3 pixels, one level: the worst error was 0.021 pixel. That checks the scaling and signs, not accuracy on real video.

### What M1 should measure before these are frozen
1. `FRAC` from 5 to 10, interpolated-pixel fraction from 4 to 8, solver mantissa 18 against 27 bits.
2. How often the ±8 pixel range limit loses a point that a larger search patch would keep.
3. Iterations actually used per level (sets typical speed), and whether 10 is worth it over 5.
4. Cleanup filter on against off; edge clamping against OpenCV's behaviour.
5. Defaults for `cfg_max_sad` and `cfg_min_score`.
6. Gyro seeding on EuRoC: points kept and iterations used with and without seeds, at 3 levels × 10 and 2 levels × 3.
7. Whether a backward check (track the point back and compare) removes bad tracks that `err` misses.

## 5. Boundaries where the fixed-point model should dump test vectors
`img_clean` out, `pyr_down` out for both levels, corner stream, corner grid, `trk_req`/`trk_rsp`. Inside the tracker: interpolated patches, `A11 A12 A22`, then per iteration `b1 b2 sad dx dy q`.
