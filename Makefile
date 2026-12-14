.PHONY: install test lint hooks scan crawl index demo record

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

demo:
	python3 scripts/run_scenarios.py

record:
	uv run python -m evals.run_eval --only S01,S02,S03,S04,S05,S06,S07,S08,S09,S10 --repeat 3 --record pass3v2
