.PHONY: setup check check-backend check-frontend check-browser format-backend

setup:
	uv sync --locked
	npm --prefix frontend ci

check: check-backend check-frontend check-browser

check-backend:
	uv lock --check
	uv run --locked ruff check app tests
	uv run --locked ruff format --check app tests
	uv run --locked mypy
	uv run --locked python -m unittest discover -s tests -v

check-frontend:
	npm --prefix frontend run lint
	npm --prefix frontend test
	npm --prefix frontend run build

check-browser:
	npm --prefix frontend run test:e2e

format-backend:
	uv run --locked ruff check --fix app tests
	uv run --locked ruff format app tests
