.PHONY: test test-lsp bench

test:
	uv run python -m ocotillo.test
	uv run python -m unittest discover -s tests -p 'test_*.py'
	$(MAKE) test-lsp
	uv run --locked --with debugpy==1.8.20 python tests/debugger_probe.py

# Keep compiler-analysis fixtures isolated from the runtime test process.
test-lsp:
	uv run python -m unittest discover -s tests/lsp -p 'test_*.py'

# Calysto Scheme 2.1.9 depends on yasi, which doesn't build on Python 3.14.
BENCH_PYTHON ?= 3.12

bench:
	UV_PROJECT_ENVIRONMENT=benchmarks/.venv uv run --python $(BENCH_PYTHON) --with calysto-scheme==2.1.9 python benchmarks/run.py $(ARGS)
