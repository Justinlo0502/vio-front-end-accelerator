# Build order and pull requests

RTL starts only after Justin has seen the M1 results.

**Rule that prevents conflicts:** a block PR touches only its own four places, and nothing else.

```
reference/rtl/<block>/   dv/<block>/   docs/blocks/<block>.md   mine/rtl/<block>/ (empty, with a README)
```

Shared code lives in `rtl/common/` and changes only in its own PR. Build files find blocks by folder, so no PR edits a shared list. Module names and ports are the same in `reference/` and `mine/`, and the tests choose one per block with a setting such as `IMPL_lk_solve=mine`.

| Wave | Milestone | Pull requests (parallel within a wave) | Needs |
|---|---|---|---|
| 1 | M2 | `common`: `vio_pkg`, `stream_sva`, FIFO, RAM wrappers | M1 formats approved |
| 2 | M2 | `lk_patch_ram` + `lk_interp`; `lk_grad` + `lk_accum`; `lk_solve` | wave 1 |
| 3 | M2 | `lk_tracker` (control and assembly) with end-to-end vectors | wave 2 |
| 4 | M3 | `cam_capture` + simulated MT9V034; `img_clean` + `pyr_down`; `corner_detect` + `corner_grid`; `sdram_ctrl` + `sdram_arb`; `patch_fetch`; `frame_writer`; `track_mgr` + `frame_sched` | wave 1 |
| 5 | M3 | full pipeline top and frame-level simulation | waves 3 and 4 |
| 6 | M4 | `frame_dma_rd`; `csr` + result buffer; `imu_if`; then the board top | wave 5 |

Wave 4 does not depend on waves 2 and 3, so both can run at once.

**Definition of done for a block:** ports match `interfaces.md`; output matches the fixed-point model bit for bit; tests cover random stalls and backpressure and reset in mid-frame; stream assertions are bound; the design note explains the block for someone new to vision.
