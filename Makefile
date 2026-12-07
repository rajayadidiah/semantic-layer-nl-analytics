PYTHON ?= .venv/bin/python
PYTHON_BOOTSTRAP ?= python3
RUN_DIR ?= data/processed/runs/final
SMOKE_DIR ?= data/processed/runs/smoke

.PHONY: install download-data inspect-data build-db verify-benchmark prepare-data test lint \
	smoke-llm run-experiment summarize-run analyze-run reproduce \
	summarize-experiment rescore-experiment summarize-rescored analyze-primary

install:
	test -x .venv/bin/python || $(PYTHON_BOOTSTRAP) -m venv .venv
	.venv/bin/python -c 'import sys; assert sys.version_info >= (3, 11), "Python 3.11+ required"'
	.venv/bin/pip install -r requirements.lock
	.venv/bin/pip install --no-deps -e .
download-data:
	$(PYTHON) -m semantic_analytics.ingestion.download
inspect-data:
	$(PYTHON) -m semantic_analytics.ingestion.inspect
build-db:
	$(PYTHON) -m semantic_analytics.database.build
verify-benchmark:
	$(PYTHON) -m semantic_analytics.evaluation.benchmark
prepare-data:
	$(MAKE) download-data
	$(MAKE) inspect-data
	$(MAKE) build-db
	$(MAKE) verify-benchmark

# New model calls are explicit and never overwrite historical outputs.
smoke-llm:
	$(PYTHON) -m semantic_analytics.evaluation.session --run-dir "$(SMOKE_DIR)" --limit 5
run-experiment:
	$(PYTHON) -m semantic_analytics.evaluation.session --run-dir "$(RUN_DIR)"
summarize-run:
	$(PYTHON) -m semantic_analytics.evaluation.report \
		--input "$(RUN_DIR)/results.jsonl" \
		--json-output "$(RUN_DIR)/summary.json" \
		--markdown-output "$(RUN_DIR)/summary.md"
analyze-run:
	$(PYTHON) -m semantic_analytics.evaluation.paired \
		--input "$(RUN_DIR)/results.jsonl" \
		--json-output "$(RUN_DIR)/paired_analysis.json" \
		--markdown-output "$(RUN_DIR)/paired_analysis.md"

# Complete workflow after credentials have been supplied. An existing session must
# keep its database unchanged; resume never silently rebuilds it.
reproduce:
	$(MAKE) install
	@if [ ! -f "$(RUN_DIR)/metadata.json" ]; then $(MAKE) prepare-data; fi
	$(MAKE) lint
	$(MAKE) test
	$(MAKE) run-experiment
	$(MAKE) summarize-run
	$(MAKE) analyze-run

# Historical November 18 artifacts remain separate.
summarize-experiment:
	$(PYTHON) -m semantic_analytics.evaluation.report
rescore-experiment:
	$(PYTHON) -m semantic_analytics.evaluation.rescore
summarize-rescored:
	$(PYTHON) -m semantic_analytics.evaluation.report \
		--input data/processed/experiment_results_rescored.jsonl \
		--json-output data/processed/experiment_summary_rescored.json \
		--markdown-output docs/experiment_summary_rescored.md
analyze-primary:
	$(PYTHON) -m semantic_analytics.evaluation.paired
test:
	$(PYTHON) -m pytest -q
lint:
	.venv/bin/ruff check .
