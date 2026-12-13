.PHONY: install test lint fmt run worker up samples

install:
	python -m venv .venv && .venv/bin/pip install -r requirements-dev.txt

test:
	.venv/bin/pytest

lint:
	.venv/bin/ruff check . && .venv/bin/ruff format --check .

fmt:
	.venv/bin/ruff check --fix . && .venv/bin/ruff format .

run:
	.venv/bin/uvicorn --factory app.main:create_app --reload

worker:
	.venv/bin/python -m app.worker

up:
	docker compose up --build

samples:
	.venv/bin/python scripts/make_samples.py
