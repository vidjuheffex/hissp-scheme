.PHONY: test

test:
	uv run scheme-test
	PYTHONPATH=".scheme-build$${PYTHONPATH:+:$$PYTHONPATH}" uv run python -m unittest discover -s tests -p 'test_*.py'
