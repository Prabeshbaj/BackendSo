# Local quality gate (T-02). CI/CD is deferred (D-16).
.PHONY: check lint typecheck test cfn-lint

check: lint typecheck test cfn-lint

lint:
	cd backend && uv run ruff check . && uv run ruff format --check .

typecheck:
	cd backend && uv run mypy

test:
	cd backend && uv run pytest

cfn-lint:
	cd backend && uv run cfn-lint ../infra/templates/*.yaml
