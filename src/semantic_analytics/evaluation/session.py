"""Durable, resumable live experiments with immutable run identity."""

from __future__ import annotations

import argparse
import json
import os
import platform
from datetime import UTC, datetime
from importlib.metadata import version
from pathlib import Path

import duckdb

from semantic_analytics.evaluation.benchmark import load_questions
from semantic_analytics.evaluation.experiment import ExperimentRecord, run_experiment
from semantic_analytics.ingestion.download import checksum
from semantic_analytics.llm.baseline import OpenAIProvider


def atomic_text(path: Path, text: str) -> None:
    """Publish complete files only; an interrupted write leaves the old file intact."""
    temporary = path.with_name(path.name + ".part")
    with temporary.open("w", encoding="utf-8") as stream:
        stream.write(text)
        stream.flush()
        os.fsync(stream.fileno())
    temporary.replace(path)


def write_records(path: Path, records: list[ExperimentRecord]) -> None:
    atomic_text(path, "".join(r.model_dump_json() + "\n" for r in records))


def read_records(path: Path) -> list[ExperimentRecord]:
    if not path.exists():
        return []
    return [
        ExperimentRecord.model_validate_json(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def run_identity(
    database: Path, benchmark: Path, model: str, questions, configurations
) -> dict:
    """Fingerprint all inputs that determine the experiment; never store the API key."""
    if not database.is_file():
        raise ValueError("Database missing; run make prepare-data first")
    if database.with_name(database.name + ".wal").exists():
        raise ValueError("Database has a WAL; close writers/checkpoint before the experiment")
    sources = [
        Path("data/manifest.yaml"),
        Path("configs/experiment.yaml"),
        Path("requirements.lock"),
        *sorted(Path("semantic").glob("*.yaml")),
        *sorted(Path("src/semantic_analytics").rglob("*.py")),
    ]
    return {
        "format_version": 1,
        "model_id": model,
        "provider": "OpenAI Chat Completions",
        "request_settings": {
            "response_format": {"type": "json_object"},
            "temperature": "not supplied (provider default)",
            "seed": "not supplied (provider default)",
            "timeout_seconds": 120,
            "automatic_retries": 0,
        },
        "question_ids": [q.id for q in questions],
        "configurations": list(configurations),
        "database_sha256": checksum(database),
        "benchmark_sha256": checksum(benchmark),
        "input_sha256": {str(path): checksum(path) for path in sources},
        "python_version": platform.python_version(),
        "dependencies": {
            name: version(name) for name in ("duckdb", "pydantic", "sqlglot", "PyYAML", "pyarrow")
        },
    }


def open_checkpoint(run_dir: Path, identity: dict) -> list[ExperimentRecord]:
    """Create or validate a run identity before any paid model request."""
    run_dir.mkdir(parents=True, exist_ok=True)
    metadata = run_dir / "metadata.json"
    checkpoint = run_dir / "checkpoint.jsonl"
    final = run_dir / "results.jsonl"
    if metadata.exists():
        original = json.loads(metadata.read_text(encoding="utf-8"))
        if original.get("identity") != identity:
            raise ValueError(
                "Run identity changed (model, input, code or runtime); choose a new run directory"
            )
    else:
        if checkpoint.exists() or final.exists():
            raise ValueError("Existing results have no matching run metadata; use a new directory")
        atomic_text(
            metadata,
            json.dumps(
                {"created_utc": datetime.now(UTC).isoformat(), "identity": identity},
                indent=2,
            ) + "\n",
        )
    saved = read_records(checkpoint)
    if final.exists() and read_records(final) != saved:
        raise ValueError("Final results and checkpoint disagree; preserve both and investigate")
    return saved


def run_checkpointed(con, questions, provider, run_dir: Path, identity: dict, configurations):
    """Resume only missing cells; atomically checkpoint each successful model result."""
    saved = open_checkpoint(run_dir, identity)
    checkpoint = run_dir / "checkpoint.jsonl"
    total = len(questions) * len(configurations)
    print(f"Run {run_dir}: {len(saved)}/{total} records already saved", flush=True)

    def save(record: ExperimentRecord) -> None:
        saved.append(record)
        write_records(checkpoint, saved)
        print(f"[{len(saved)}/{total}] {record.question_id}/{record.configuration}", flush=True)

    records = run_experiment(
        con, questions, provider,
        configurations=tuple(configurations),
        completed=saved,
        on_record=save,
    )
    # Normalize ordering in both files, so a complete resume is also deterministic.
    write_records(checkpoint, records)
    write_records(run_dir / "results.jsonl", records)
    return records


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", type=Path, default=Path("data/processed/analytics.duckdb"))
    parser.add_argument("--benchmark", type=Path, default=Path("benchmark/questions.jsonl"))
    parser.add_argument("--run-dir", type=Path, required=True)
    parser.add_argument("--limit", type=int)
    parser.add_argument("--configurations", nargs="+", choices=list("ABCD"), default=list("ABCD"))
    args = parser.parse_args()
    if args.limit is not None and args.limit < 1:
        parser.error("--limit must be positive")
    if len(set(args.configurations)) != len(args.configurations):
        parser.error("Configurations must be unique")

    try:
        questions = load_questions(args.benchmark)
        if args.limit is not None:
            questions = questions[:args.limit]
        provider = OpenAIProvider()
        identity = run_identity(
            args.database, args.benchmark, provider.model, questions, args.configurations
        )
        args.run_dir.mkdir(parents=True, exist_ok=True)
        # POSIX advisory lock: automatically released on exit, including an interrupted run.
        import fcntl

        with (args.run_dir / ".run.lock").open("a") as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as exc:
                raise ValueError("Another process is using this run directory") from exc
            with duckdb.connect(str(args.database), read_only=True) as con:
                con.execute("SET threads=2")
                con.execute("SET memory_limit='1GB'")
                records = run_checkpointed(
                    con, questions, provider, args.run_dir, identity, args.configurations
                )
        print(f"Completed {len(records)} records: {args.run_dir / 'results.jsonl'}")
    except KeyboardInterrupt:
        raise SystemExit(
            "Interrupted; resume the same run directory to reuse saved records"
        ) from None
    except (OSError, ValueError, RuntimeError) as exc:
        raise SystemExit(f"Run stopped: {exc}. Saved checkpoints are retained.") from None


if __name__ == "__main__":
    main()
