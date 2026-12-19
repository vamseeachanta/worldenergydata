# MANDATORY: All operations use parallel processing where applicable

.PHONY: all install test lint format clean parallel-check

# Default target runs everything in parallel
all: parallel-check
	@echo "🚀 Running all tasks in PARALLEL..."
	@$(MAKE) -j4 install test lint format

parallel-check:
	@echo "✓ Parallel processing is MANDATORY and enabled"

install:
	@echo "📦 Installing dependencies (parallel)..."
	@uv pip install -e . --compile

install-dev:
	@echo "📦 Installing dev dependencies (parallel)..."
	@uv pip install -e .[dev] --compile

test:
	@echo "🧪 Running tests (parallel)..."
	@pytest -n auto --dist loadscope

lint:
	@echo "🔍 Running linters (parallel)..."
	@echo "Running flake8..." & flake8 . & \
	echo "Running mypy..." & mypy . & \
	echo "Running pylint..." & pylint . & \
	wait

format:
	@echo "✨ Formatting code (parallel)..."
	@black . & isort . & wait

clean:
	@echo "🧹 Cleaning (parallel)..."
	@find . -type f -name "*.pyc" -delete & \
	find . -type d -name "__pycache__" -delete & \
	find . -type d -name ".pytest_cache" -exec rm -rf {} + 2>/dev/null & \
	find . -type d -name ".mypy_cache" -exec rm -rf {} + 2>/dev/null & \
	wait

# BSEE data management
.PHONY: data data-dry

# Run the script directly so uv uses its inline dependencies without a workspace sync.
BSEE_PYTHONPATH := src:packages/worldenergydata-core/src:packages/worldenergydata-bsee/src

# eWell WAR April 2004 coverage floor: reported, not confirmed from an agency page.
data:  ## Download BSEE datasets (~300 MB, ~8 min)
	PYTHONPATH="$(BSEE_PYTHONPATH)" uv run scripts/refresh_bsee_all.py

data-dry:  ## Show what data would be downloaded
	PYTHONPATH="$(BSEE_PYTHONPATH)" uv run scripts/refresh_bsee_all.py --dry-run

# Existing local data only; pickle sources need an explicit --trust-pickles.
.PHONY: unpack-bsee
BSEE_INGEST_PYTHON ?= python3
BSEE_SOURCE_ROOT ?= data/modules/bsee
BSEE_INGEST_ARGS ?=
unpack-bsee:  ## Convert local BSEE binary/ZIP tables and update the catalog
	$(BSEE_INGEST_PYTHON) scripts/ingest/bsee_binary_ingest.py --source-root "$(BSEE_SOURCE_ROOT)" $(BSEE_INGEST_ARGS)

# Parallel file processing example
process-files:
	@echo "📁 Processing files in parallel..."
	@python -c "from .common.parallel_utils import ParallelProcessor; \
	            p = ParallelProcessor(); \
	            p.process_files(['*.py'], lambda x: print(f'Processing {x}'))"

# Benchmark parallel vs sequential
benchmark:
	@echo "📊 Benchmarking parallel processing..."
	@time $(MAKE) all
	@echo "Parallel processing is MANDATORY for efficiency!"

# Git Management Commands (MANDATORY)
.PHONY: git-sync git-commit git-push git-pr git-clean git-status git-flow

git-sync:
	@python .git-commands/slash_commands.py sync

git-commit:
	@python .git-commands/slash_commands.py commit

git-push:
	@python .git-commands/slash_commands.py push

git-pr:
	@python .git-commands/slash_commands.py pr

git-clean:
	@python .git-commands/slash_commands.py clean

git-status:
	@python .git-commands/slash_commands.py status

git-flow:
	@python .git-commands/slash_commands.py flow

# Parallel Git operations for efficiency
git-parallel: parallel-check
	@echo "🚀 Running Git operations in parallel..."
	@$(MAKE) -j3 git-sync git-status git-clean

# Local normalized inputs and generated outputs are supplied explicitly.
.PHONY: onepager
PYTHON ?= python
onepager:
	@test -n "$(INPUT)" -a -n "$(AS_OF)" -a -n "$(OUTPUT)" -a -n "$(OPERATOR)"
	PYTHONPATH="src:packages/worldenergydata-texas_rrc/src:$(PYTHONPATH)" $(PYTHON) -m worldenergydata.texas_rrc.operator_screen --input "$(INPUT)" --as-of "$(AS_OF)" --output "$(OUTPUT)" --operator "$(OPERATOR)"

# Per-operator one-pager from the BSEE OGOR-A small-operator screen (#1128).
# Writes operator-<OPERATOR>.md, .html and a one-page .pdf to OUT_DIR; exits 1
# if the PDF runs past one page.
.PHONY: onepager-ogor
onepager-ogor:
	@test -n "$(POLICY)" -a -n "$(OGOR_CSV)" -a -n "$(OUT_DIR)" -a -n "$(OPERATOR)"
	PYTHONPATH="src:packages/worldenergydata-bsee/src:$(PYTHONPATH)" $(PYTHON) -m worldenergydata.analysis.small_operator_screen.onepager --input "$(POLICY)" --ogor-csv $(OGOR_CSV) --operator "$(OPERATOR)" --out-dir "$(OUT_DIR)" --pdf $(if $(RETRIEVED),--retrieved "$(RETRIEVED)")
