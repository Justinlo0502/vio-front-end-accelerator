PY ?= .venv/bin/python

.PHONY: test test-mine
test:
	IMPL=reference $(PY) -m pytest -q tests

test-mine:
	IMPL=mine $(PY) -m pytest -q -rs tests
