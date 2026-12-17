# Evaluating Semantic Layers for Reliable Natural-Language Analytics

Northeastern University | CS 5130 | Fall 2026  
Raja Yadidiah Dakey and Karthik Barma

## Overview

A Text-to-SQL evaluation system that measures whether versioned business definitions
and static SQL validation improve analytics correctness. Schema-only prompts can produce
executable SQL that answers the wrong business question, such as averaging total charges
instead of base fares. Our pipeline ingests official NYC TLC records, builds a canonical
DuckDB model, injects semantic definitions selectively, and compares query results against
fixed reference SQL.

- **11,199,059 trips**, 265 taxi zones; Yellow and Green taxis, January to March 2026.
- **50 benchmark questions** (42 reference SQL queries, 8 unsupported), 4 configurations.
- **200 live model calls** in the primary experiment; accuracy improves from **74% to 96%**
  with semantic grounding alone.
- **65 tests passed locally**, including the real-data integration test; **64 non-integration
  tests passed in CI**, with Ruff passing.
- Reproducible ingestion, isolated environment, resumable sessions and offline analysis.

## Results

The primary experiment evaluated 50 questions under A/B/C/D for **200 model calls** using
`gpt-6-luna` (the configured model identifier). After a
scorer correction described below, the same saved model outputs were re-executed and re-scored
offline.

| Config | Accuracy | Answerable | Unsupported | Semantic | Median model + re-execution ms |
|---|---:|---:|---:|---:|---:|
| A | 74.0% | 69.0% | 100.0% | 0.0% | 2931.6 |
| B | 96.0% | 95.2% | 100.0% | 100.0% | 3227.7 |
| C | 74.0% | 69.0% | 100.0% | 0.0% | 2776.5 |
| D | 92.0% | 90.5% | 100.0% | 81.8% | 3060.3 |

In this run, explicit semantic definitions produced the main accuracy improvement. Adding the
validator alone did not change overall accuracy: A and C both scored 74%. B achieved the highest
accuracy at 96%. D remained high at 92%, but did not outperform B in this single run. This does
not establish that validation is harmful; the validator is intentionally non-repairing and checks
SQL structure/schema rather than business meaning.

All four configurations correctly abstained on all eight unsupported questions.

### Paired analysis

The original corrected results are preserved in [a question-level correctness matrix](results/primary_correctness.csv)
with [provenance](results/README.md). The analysis pairs the same 50 questions across configurations
and applies two-sided exact McNemar tests with Holm adjustment over four contrasts.

| Contrast | Gains | Losses | Change (pp) | Exact p | Holm p |
|---|---:|---:|---:|---:|---:|
| A → B: semantics without validator | 13 | 2 | +22 | 0.0074 | 0.0295 |
| C → D: semantics with validator | 11 | 2 | +18 | 0.0225 | 0.0674 |
| A → C: validator without semantics | 1 | 1 | 0 | 1.0000 | 1.0000 |
| B → D: validator with semantics | 0 | 2 | -4 | 0.5000 | 1.0000 |

All four configurations answered 29/31 non-semantic answerable questions correctly.
On the 11 convention-dependent questions, A/B/C/D answered 0/11, 11/11, 0/11 and 9/11,
respectively. Only A→B meets a 0.05 threshold after the four-comparison adjustment.
The results are exploratory on a designed benchmark, not proof of generalization or
repeat-run stability. See [paired analysis and limitations](docs/final_analysis.md).

## Quick start

Python 3.11+ and Make are required. The following commands do not require a dataset or
API credentials:

```sh
git clone https://github.com/rajayadidiah/semantic-layer-nl-analytics.git
cd semantic-layer-nl-analytics
make install
make lint
make test
make analyze-primary
```

The integration test skips when the real database is absent. The paired results are
recomputed from the tracked correctness matrix, not from a new model run.

For a new live experiment, securely set `OPENAI_API_KEY` and `OPENAI_MODEL`, then use
`make reproduce` with a new run directory (see [Reproduce](#reproduce) below).

## Repository structure

| Path | Purpose |
|---|---|
| `src/semantic_analytics/ingestion/` | Source retrieval, frozen manifests and integrity checks |
| `src/semantic_analytics/transforms/` | Schema normalization and quality reporting |
| `src/semantic_analytics/database/` | Canonical DuckDB tables |
| `src/semantic_analytics/semantics/` | Load and validate semantic definitions |
| `src/semantic_analytics/llm/` | Provider interface and structured SQL generation |
| `src/semantic_analytics/validation/` | Experimental SQLGlot validation |
| `src/semantic_analytics/evaluation/` | Execution, scoring, sessions, rescoring and reporting |
| `semantic/` | Versioned entities, metrics, dimensions and relationships |
| `benchmark/` | Questions, reference SQL and scoring metadata |
| `configs/` | Experiment configuration |
| `data/manifest.yaml` | Frozen official data sources |
| `tests/` | Unit, regression and integration tests |
| `results/` | Primary correctness matrix and provenance |
| `docs/` | Architecture, data quality, failure analysis and project history |

## Fixed research design

| Configuration | Semantic definitions | SQL validator |
|---|---|---|
| A | No | No |
| B | Yes | No |
| C | No | Yes |
| D | Yes | Yes |

All cells use identical base instructions and can return `UNSUPPORTED`. Semantics are added only
to B/D. The validator runs once in C/D; there is no LLM repair/retry loop. This is a simple
Text-to-SQL experiment, with no agents, RAG, vector database, frontend, or web service.
`configs/experiment.yaml` freezes this design.

## Engineering and reliability

- **Isolation:** `.venv`, pinned dependencies in `requirements.lock`, explicit model and
  API credentials. No automatic environment-file loading.
- **Data integrity:** frozen SHA-256 hashes and byte sizes, required columns, unique
  zone IDs and transactional table replacement.
- **Safety and separation:** structured response validation, optional SQLGlot checks,
  and a separate shared read-only execution guard for all four configurations.
- **Failure handling:** safe provider error messages, request timeouts, malformed-response
  checks, rejected unsafe SQL and bounded result sizes. No automatic retry or repair
  is a deliberate experimental control.
- **Recovery:** exclusive run-directory lock, fingerprints for model/data/code/environment,
  atomic checkpoints after completed observations, and resume of missing cells only.
  A request interrupted before checkpointing may be repeated on explicit resume.
- **Automation:** Make targets coordinate environment setup, data preparation, testing,
  experiment execution and reporting. Offline analysis needs no API access.

## Dataset

Only the [official TLC trip-record page](https://www.nyc.gov/site/tlc/about/tlc-trip-record-data.page)
is used to discover download links for:

- Yellow Taxi: January, February, March 2026 (`yellow_tripdata_2026-01/02/03.parquet`).
- Green Taxi: January, February, March 2026 (`green_tripdata_2026-01/02/03.parquet`).
- `taxi_zone_lookup.csv`.

The downloader requires those exact seven basenames on the official page. It never substitutes
another quarter or an unofficial mirror. The committed frozen manifest records the observed URL, SHA-256, bytes, rows,
and Arrow schema for every source. Subsequent downloads use those URLs and reject changed
source bytes. Downloaded data and generated databases are never committed.

## Reproduce

Use Python 3.11+ from the repository root. Development was tested with Python 3.12.14 on Linux.
Direct dependency versions are pinned in `pyproject.toml`; `requirements.lock` records all installed
runtime/test dependency versions. No API credentials are required for data work, rescoring, or tests.

If you have the original corrected JSONL locally, verify the same comparisons directly:

```sh
.venv/bin/python -m semantic_analytics.evaluation.paired \
  --input data/processed/experiment_results_rescored.jsonl
```

### Run a new end-to-end experiment

Use macOS or Linux with Python 3.11 or later and GNU Make. Set your own API key securely
in the shell and set `OPENAI_MODEL` to the chosen model identifier before running:

```sh
export OPENAI_MODEL=gpt-6-luna
make reproduce PYTHON_BOOTSTRAP=python3.12 RUN_DIR=data/processed/runs/replication
```

This installs the pinned environment, retrieves/verifies the frozen sources, builds the
database, verifies the gold benchmark, runs lint/tests, performs the 200 live model requests,
and produces aggregate and paired reports. It requires network access, an accessible model,
API credits, and local disk space; it is not a deterministic reproduction of historical
model outputs.

For individual stages, use `make prepare-data`, `make smoke-llm` (a separate five-question
session), `make run-experiment RUN_DIR=...`, `make summarize-run RUN_DIR=...`, and
`make analyze-run RUN_DIR=...`. To resume an interrupted experiment, run the same command
with the same run directory, inputs, environment, and model. A completed session is reused
without generating more observations. The session rejects changed model/input/code fingerprints.
It retains completed records, but a request interrupted before its checkpoint may be submitted
again on an explicit resume. No requests are automatically retried.
The old `make rescore-experiment`, `make summarize-rescored`, and `make summarize-experiment`
targets still address the historical November artifacts.

`make install` installs the version lock and the editable package. All commands use relative paths.
Data retrieval requires HTTPS access to `www.nyc.gov` and `d37ci6vzurychx.cloudfront.net`; allow
any additional official redirect destination only after inspecting an actual response.
A blocked/missing source is an error, not permission to substitute data. The six Parquet files are
processed by DuckDB with two threads and a 1 GB memory limit; trips are not loaded into a Python
DataFrame. Available disk must accommodate both downloaded files and the materialized database.
Exact source sizes are in the manifest; generated database size depends on DuckDB storage version.

Outputs:

- `docs/schema_comparison.md`: regenerated from verified real source metadata.
- `data/manifest.yaml`: frozen version-controlled source URLs, hashes, sizes, rows, and schemas.
- `data/processed/analytics.duckdb`: `canonical_trips` and `taxi_zones` tables.
- `data/processed/quality_summary.json` and `docs/data_quality.md`: raw anomaly counts and observed
  null rates, no deletion.
- `data/processed/benchmark_verification.json`: query execution status/result row counts,
  not model accuracy or proof of semantic correctness.
- `data/processed/experiment_results.jsonl`: saved live model outputs and original scoring.
- `data/processed/experiment_results_rescored.jsonl`: same saved model outputs after offline
  re-execution and corrected scoring.
- `data/processed/experiment_summary_rescored.json`: corrected historical aggregate metrics.
- `results/primary_correctness.csv`: tracked compact historical correctness matrix.
- `data/processed/primary_analysis.json` and `primary_analysis.md`: generated paired statistics.
- `RUN_DIR/metadata.json`: model ID, creation time, request settings, dependency versions,
  and input/code fingerprints (never the API key).
- `RUN_DIR/checkpoint.jsonl`: atomic saved observations; `results.jsonl` is published only
  after the complete requested run; `summary.json`, `summary.md`, and paired reports follow.

The build verifies frozen source checksums, required columns, and unique lookup IDs. Rebuilding
replaces analytical tables transactionally; it preserves all source trip rows with provenance.
The frozen manifest, generated schema report, and quality summary document are tracked in Git.
Large generated data and experiment-output files remain local unless intentionally selected for
version control.

## Analytical conventions and benchmark

[Canonical model](docs/canonical_model.md) documents verified mappings and explicit zone joins.
`semantic/*.yaml` contains project conventions, **not official TLC business definitions**. The
`valid_trip` v0.1.0 rule excludes invalid/missing timestamps, nonpositive distance, negative
fare/total, out-of-Q1 pickup timestamps, unmatched zones, and zone IDs 264/265. These exclusions
apply only when a query asks for the convention. No rows are deleted from canonical storage.

`benchmark/questions.jsonl` has **50 fixed questions**: 42 answerable gold-SQL cases and
8 deliberately unsupported cases. It includes aggregation, temporal, quality, geographic,
business-semantic, and unsupported families. Benchmark records also carry difficulty,
order-sensitivity, and numeric-tolerance metadata. Raw-record questions have no implicit validity
filter. Unsupported questions cover information absent from the observed TLC schemas, such as
driver salary, fuel expense, rider age, weather effects, driver identity, and dispatch time.

## Baseline and validator

`semantic_analytics.llm.baseline` supplies `Provider`, `FakeProvider`, and `OpenAIProvider`.
`generate(question, schema, provider, semantics=False)` returns a validated JSON SQL/UNSUPPORTED
response. `evaluation.run.run_question` selects A/B/C/D and performs the optional experimental
validator pass. `evaluation.execution` provides the shared runtime read-only safety gate,
`evaluation.scoring` compares executed results against gold outputs,
`evaluation.experiment` runs the complete A/B/C/D benchmark,
`evaluation.rescore` re-scores saved outputs without an LLM call, and
`evaluation.report` aggregates configuration-level metrics and failure categories.
`evaluation.session` orchestrates checkpointed live runs; `evaluation.paired` computes
question-paired contrasts and subgroup statistics without an API call.

Export `OPENAI_API_KEY` and `OPENAI_MODEL` securely in the shell for live model runs.
There is **no default model** and no automatic `.env` loading. `.env.example` contains names only.
The provider uses one OpenAI HTTPS request and JSON response format. Do not commit secrets or log
credentials.

`validation.sql.validate` uses SQLGlot to check one SELECT, reject writes/DDL, external table scans,
unknown tables and resolvable unknown columns. It supports CTEs, joins, and set queries. This is
the experimental validator used only in C/D. A separate shared runtime guard is used before
execution in every cell so A/B are still protected from writes and external file scans without
receiving the C/D schema validator. Generated SQL executes only through a read-only DuckDB
connection with an output-row limit.

## Tests and CI

```sh
make test
make lint
.venv/bin/python -m pytest -q -m integration
```

Current CI passes Ruff and **64 non-integration tests** (one integration test deselected).
The local macOS run passed **all 65 tests**, including integration. Tests cover ingestion,
canonical transformation, quality counts, semantic definitions, benchmark execution,
result normalization, alias/column-order and numeric tolerance, read-only execution,
offline rescoring, A/B/C/D routing, validator separation, abstention, structured reporting,
provider failures, checkpointing, resume identity and paired statistics. CI never contacts a
live LLM or stores API credentials.

### Local verification (December 2026)

During December local verification, we ran `make test`, `make lint`
and `make analyze-primary` on macOS. All **65 tests passed**, including the real-data
integration test; Ruff passed, and the paired analysis reproduced the 37/48/37/46
correctness counts and all reported adjusted p-values. The historical 200-call run
remains the primary experiment; a fresh full paid replication is not claimed.

On December 16, the live session smoke test completed all 20 observations for questions
q01–q05 across A/B/C/D (`make smoke-llm SMOKE_DIR=data/processed/runs/smoke-dec16`).
The session recorded all 20 results in its separate run directory. This verifies live
execution of the new session workflow on a five-question subset; it is not a full
replication or a replacement for the historical accuracy results.

To compare the tracked correctness matrix directly with the original locally saved
rescored JSONL (no model requests):

```sh
.venv/bin/python - <<'PY'
from pathlib import Path
from semantic_analytics.evaluation.benchmark import load_questions
from semantic_analytics.evaluation.paired import load_matrix

questions = load_questions()
archived = load_matrix(Path("results/primary_correctness.csv"), questions)
original = load_matrix(
    Path("data/processed/experiment_results_rescored.jsonl"), questions
)
assert archived == original
print("All 200 correctness outcomes match.")
PY
```

The source data, database and original model responses remain local; the tracked
matrix enables independent analysis without API credentials. New paid experiments
are kept in separate run directories and must not be substituted for the historical
results without reporting them as separate replications.


## Development notes

The November milestones are documented in [the progress update](docs/progress_update_nov18.md).
The December engineering update introduced resumable sessions and paired analysis without
changing historical generated SQL. See [final analysis](docs/final_analysis.md) for limitations.

### Scoring correction

The first summary from the same 200 saved model outputs reported A/B/C/D accuracy of
64% / 90% / 64% / 88%. Manual failure review showed that the scorer could treat equivalent result
sets as different when the model changed both column aliases and SELECT-column order. The scorer
was corrected to test equivalent column permutations for compact result sets, and regression tests
were added. The **same saved model outputs** were then re-executed and re-scored locally with
`make rescore-experiment`; no new model calls were made and the raw model responses were not
changed. The corrected results above are the primary results for this run.

See [failure analysis](docs/failure_analysis.md) for the remaining errors and
[the November progress update](docs/progress_update_nov18.md) for implementation evidence.

