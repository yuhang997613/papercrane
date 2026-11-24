# Papercrane Artifact Lifecycle — developer entry points.
# `make check` is the same gate CI runs.

PY ?= python
PYTEST ?= $(PY) -m pytest

.PHONY: all verify test check collect clean help

all: check

help:
	@echo "Targets:"
	@echo "  make verify    provenance + compile + README link check (stdlib only)"
	@echo "  make test      unit tests (papercrane/tests, 29 tests)"
	@echo "  make collect   show which tests pytest would collect"
	@echo "  make check     verify + test (the CI gate)"
	@echo "  make clean     remove __pycache__ and .pytest_cache"

verify:
	$(PY) verify.py

test:
	$(PYTEST) -q

collect:
	$(PYTEST) -q --collect-only

check: verify test

clean:
	-$(PY) -c "import pathlib, shutil; [shutil.rmtree(p, ignore_errors=True) for p in list(pathlib.Path('.').rglob('__pycache__')) + [pathlib.Path('.pytest_cache')]]"
