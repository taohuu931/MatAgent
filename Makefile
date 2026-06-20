.ONESHELL:
ENV_PREFIX=$(shell python -c "if __import__('pathlib').Path('.venv/bin/pip').exists(): print('.venv/bin/')")

.PHONY: help
help:             ## Show the help.
	@echo "Usage: make <target>"
	@echo ""
	@echo "Targets:"
	@fgrep "##" Makefile | fgrep -v fgrep

.PHONY: install
install:          ## Install the project in dev mode.
	$(ENV_PREFIX)pip install -e .

.PHONY: install-test
install-test:     ## Install with test dependencies.
	$(ENV_PREFIX)pip install -e ".[test]"

.PHONY: fmt
fmt:              ## Format code using black & isort.
	$(ENV_PREFIX)isort matagent/
	$(ENV_PREFIX)black -l 100 matagent/
	$(ENV_PREFIX)black -l 100 tests/

.PHONY: lint
lint:             ## Run flake8, black, mypy linters.
	$(ENV_PREFIX)flake8 matagent/
	$(ENV_PREFIX)black -l 100 --check matagent/
	$(ENV_PREFIX)black -l 100 --check tests/

.PHONY: test
test: lint        ## Run tests and generate coverage report.
	$(ENV_PREFIX)pytest -v --cov=matagent -l --tb=short tests/

.PHONY: clean
clean:            ## Clean unused files.
	@find ./ -name '*.pyc' -exec rm -f {} \;
	@find ./ -name '__pycache__' -exec rm -rf {} \;
	@find ./ -name 'Thumbs.db' -exec rm -f {} \;
	@find ./ -name '*~' -exec rm -f {} \;
	@rm -rf .cache .pytest_cache .mypy_cache
	@rm -rf build dist *.egg-info
	@rm -rf htmlcov

.PHONY: docs
docs:             ## Build the documentation.
	@echo "building documentation ..."
