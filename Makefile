VENV_BIN := .venv/bin

.DEFAULT_GOAL := help
.PHONY: help sync format format-check lint typecheck deps test build bundle docs docs-tables versions check check-full clean schema

help:  ## Show developer commands
	@grep -E '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) \
		| awk 'BEGIN{FS=":.*?## "}{printf "  \033[36m%-14s\033[0m %s\n", $$1, $$2}'

sync:  ## Synchronize the development environment
	uv sync --group dev

format:  ## Format and autofix source and tests
	$(VENV_BIN)/ruff format src tests scripts
	$(VENV_BIN)/ruff check --fix src tests scripts

format-check:  ## Check formatting without changing files
	$(VENV_BIN)/ruff format --check src tests scripts

lint:  ## Run Ruff lint checks
	$(VENV_BIN)/ruff check src tests scripts

typecheck:  ## Run standard Pyright in strict mode
	$(VENV_BIN)/pyright

deps:  ## Validate dependency declarations
	$(VENV_BIN)/deptry .

test:  ## Run tests with branch coverage
	$(VENV_BIN)/pytest --cov --cov-branch

schema:  ## Regenerate the published snapshot JSON Schema
	$(VENV_BIN)/python -c "import json; from apb_catalog.snapshot import SCHEMA_FILE, snapshot_json_schema; open(f'src/apb_catalog/data/{SCHEMA_FILE}', 'w').write(json.dumps(snapshot_json_schema(), indent=2) + '\\n')"

build:  ## Build and validate source and wheel distributions
	uv build
	$(VENV_BIN)/twine check dist/*

bundle:  ## Build the language bundle (catalog tables) and its test bundle (expected answers) into build/
	$(VENV_BIN)/python -m scripts.build_bundle build

versions:  ## Rewrite versions.csv from APB2's packaged rules
	$(VENV_BIN)/python -m scripts.versions

docs-tables:  ## Regenerate the Sets page tables from the packaged sets
	$(VENV_BIN)/python -m scripts.coverage_tables

docs:  ## Build user documentation with strict warnings
	uv run --group docs zensical build --clean --strict

check:  ## Run every merge-blocking quality gate
	$(MAKE) format-check lint typecheck deps test build docs

check-full: check  ## Resolve a DIA-NN field using the installed wheel outside the checkout
	@set -eu; \
	wheel="$(CURDIR)/dist/apb_catalog-$$(uv version --short)-py3-none-any.whl"; \
	cd "$${TMPDIR:-/tmp}"; \
	output=$$(uv run --isolated --no-project --python "$(CURDIR)/$(VENV_BIN)/python" \
		--with "$$wheel" apb-catalog meaning confidence_alpha --format csv \
		--software DIA-NN --software-version 2.2.0); \
	printf '%s\n' "$$output" | grep -F 'DIA-NN,2.x,peptidoform_ion,layers,,Q_Value,q_value,'

clean:  ## Remove generated build and quality artifacts
	$(VENV_BIN)/python -c "import shutil; [shutil.rmtree(path, ignore_errors=True) for path in ('build', 'dist', 'public', '.pytest_cache', '.ruff_cache')]"
