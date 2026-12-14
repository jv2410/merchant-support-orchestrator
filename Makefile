.PHONY: install test lint hooks scan crawl index demo record agreement agreement-blind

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
	uv run python -m evals.run_eval --only S01,S02,S03,S04,S05,S06,S07,S08,S09,S10 --repeat 5 --record pass3v8


# Both judges of pass3v4 run 1 (passages + tool results) vs the human labels in evals/manual_labels_pass3v4.csv
agreement:
	uv run python -m evals.judge_compare

# Blind labels (pass3v6 run 1 and sealed3) vs both judges: make agreement-blind LABELS=path.csv
agreement-blind:
	uv run python -m evals.judge_compare --blind $(LABELS)
