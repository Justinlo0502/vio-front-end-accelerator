# VIO front-end accelerator

A camera motion-tracking accelerator for the Terasic DE1-SoC (Cyclone V 5CSEMA5F31C6).
The FPGA finds and tracks points in the video. Software turns those tracks and IMU data
into a position. Inspired by [MIT's Navion chip](https://arxiv.org/abs/1809.05780).

**Status:** the software models track points on recorded video. See the
[M1 report](docs/m1/report.md). There is no RTL yet, and no synthesis, timing or resource results.

## Layout

| Folder | What is in it |
|---|---|
| `reference/` | The complete reference version |
| `mine/` | Justin's rebuild, with the same file names as `reference/` |
| `tests/` | One set of tests that runs against either version |
| `scripts/` | Setup and data tools |
| `docs/` | Architecture, design notes and reports |

## Set up in WSL2 (Ubuntu)

```sh
./scripts/setup.sh      # Python packages in .venv; asks for sudo only if python3-venv or make is missing
make test               # tests against reference/
make test-mine          # the same tests against mine/; blocks not written yet are skipped
```

## Rebuild a block

1. Read the block in `reference/`, then close it.
2. Create the same file in `mine/`, for example `mine/models/pyramid.py`.
3. Run `make test-mine` until its tests pass.

Tests get a block through the `load` fixture in `tests/conftest.py`, so they never name
`reference/` directly. In tests that need several blocks, any block missing from `mine/` is skipped.

## Reproduce the M1 results

```sh
sudo apt-get install -y ffmpeg
make data     # downloads about 2 GB of EuRoC recordings, needs about 4 GB of disk
make m1       # about 3 minutes on 4 cores; results and overlay videos go to out/m1/
```

The recordings are "In Copyright - Non-Commercial Use Permitted", so `data/` and `out/` are
git-ignored. Keep them out of commits.
