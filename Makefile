.PHONY: install test lint hooks

install:
	uv sync

test:
	uv run pytest

lint:
	uv run ruff check .

hooks:
	git config core.hooksPath .githooks
