.PHONY: install test lint hooks scan crawl index

install:
	uv sync

test:
	uv run pytest

lint:
	uv run ruff check .

hooks:
	git config core.hooksPath .githooks

scan:
	gitleaks git --no-banner --redact .

crawl:
	uv run python -m app.rag.crawl

index:
	uv run python -m app.rag.index
