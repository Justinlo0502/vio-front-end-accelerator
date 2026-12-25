PY ?= .venv/bin/python
export OMP_NUM_THREADS = 1

.PHONY: test test-mine data m1
test:
	IMPL=reference $(PY) -m pytest -q tests

test-mine:
	IMPL=mine $(PY) -m pytest -q -rs tests

# Downloads about 2 GB and needs about 4 GB of disk. Non-commercial use only.
data:
	$(PY) scripts/get_euroc.py V1_01_easy --frames 3000
	$(PY) scripts/get_euroc.py V1_03_difficult --frames 3000

# Every number in docs/m1/report.md, plus the overlay videos. Needs `make data` and ffmpeg.
m1:
	mkdir -p out/m1
	$(PY) scripts/sweep_formats.py 2 | tee out/m1/sweep_noise2.txt
	$(PY) scripts/sweep_formats.py 0 | tee out/m1/sweep_noise0.txt
	$(PY) scripts/sweep_formats.py 0 0.25 | tee out/m1/sweep_low_contrast.txt
	$(PY) scripts/run_tracking.py | tee out/m1/tracking.txt
	$(PY) scripts/sweep_gyro.py | tee out/m1/gyro.txt
	$(PY) scripts/make_video.py
