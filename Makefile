.PHONY: test test-lsp bench

test:
	uv run python -m ocotillo.test
	uv run python -m unittest discover -s tests -p 'test_*.py'

test-lsp:
	uv run python -m unittest discover -s research/compiler-analysis -p '*_test.py'
	uv run python research/compiler-analysis/probe.py
	uv run python research/compiler-analysis/provenance.py
	uv run python research/compiler-analysis/project.py

# Calysto Scheme 2.1.9 depends on yasi, which doesn't build on Python 3.14.
BENCH_PYTHON ?= 3.12

bench:
	UV_PROJECT_ENVIRONMENT=benchmarks/.venv uv run --python $(BENCH_PYTHON) --with calysto-scheme==2.1.9 python benchmarks/run.py $(ARGS)
