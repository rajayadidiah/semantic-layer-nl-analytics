"""Question-paired analysis of a complete four-cell experiment, without API calls."""

from __future__ import annotations

import argparse
import csv
import json
import math
from pathlib import Path

from semantic_analytics.evaluation.benchmark import Question, load_questions
from semantic_analytics.evaluation.experiment import ExperimentRecord

CELLS = ("A", "B", "C", "D")
CONTRASTS = (("A", "B"), ("C", "D"), ("A", "C"), ("B", "D"))
Matrix = dict[str, dict[str, bool]]


def load_matrix(path: Path, questions: list[Question]) -> Matrix:
    """Load either the published correctness matrix or original scored JSONL."""
    expected = {q.id: q for q in questions}
    matrix: Matrix = {}

    def insert(question_id: str, cell: str, correct: bool) -> None:
        if question_id not in expected or cell not in CELLS:
            raise ValueError(f"Unexpected observation: {question_id}/{cell}")
        row = matrix.setdefault(question_id, {})
        if cell in row:
            raise ValueError(f"Duplicate observation: {question_id}/{cell}")
        row[cell] = correct

    if path.suffix.lower() == ".csv":
        with path.open(newline="", encoding="utf-8") as stream:
            reader = csv.DictReader(stream)
            if reader.fieldnames != ["question_id", *CELLS]:
                raise ValueError("CSV must have columns question_id,A,B,C,D")
            for row in reader:
                if any(row.get(cell) not in {"0", "1"} for cell in CELLS):
                    raise ValueError("Correctness cells must be 0 or 1")
                for cell in CELLS:
                    insert(row["question_id"], cell, row[cell] == "1")
    else:
        for line in path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            record = ExperimentRecord.model_validate_json(line)
            question = expected.get(record.question_id)
            if question is None or (
                record.family != question.family
                or record.answerable != question.answerable
                or record.requires_semantics != question.requires_semantics
            ):
                raise ValueError(f"Benchmark mismatch: {record.question_id}")
            insert(record.question_id, record.configuration, record.correct)

    if set(matrix) != set(expected) or any(set(row) != set(CELLS) for row in matrix.values()):
        raise ValueError("Paired analysis requires every question under all four configurations")
    if not matrix:
        raise ValueError("Cannot analyze an empty benchmark")
    return matrix


def exact_mcnemar(gains: int, losses: int) -> float:
    """Two-sided exact conditional binomial test for discordant pairs."""
    n = gains + losses
    if n == 0:
        return 1.0
    tail = sum(math.comb(n, k) for k in range(min(gains, losses) + 1)) / (2**n)
    return min(1.0, 2 * tail)


def holm_adjust(p_values: list[float]) -> list[float]:
    """Holm step-down correction over the four reported pairwise contrasts."""
    adjusted = [0.0] * len(p_values)
    previous = 0.0
    for rank, index in enumerate(sorted(range(len(p_values)), key=p_values.__getitem__)):
        previous = min(1.0, max(previous, (len(p_values) - rank) * p_values[index]))
        adjusted[index] = previous
    return adjusted


def wilson_interval(correct: int, n: int) -> list[float] | None:
    if not n:
        return None
    z = 1.959963984540054
    p = correct / n
    denominator = 1 + z * z / n
    center = (p + z * z / (2 * n)) / denominator
    radius = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denominator
    return [max(0.0, center - radius), min(1.0, center + radius)]


def analyze(matrix: Matrix, questions: list[Question]) -> dict:
    groups = {
        "overall": questions,
        "answerable": [q for q in questions if q.answerable],
        "unsupported": [q for q in questions if not q.answerable],
        "semantic": [q for q in questions if q.requires_semantics],
        "nonsemantic_answerable": [
            q for q in questions if q.answerable and not q.requires_semantics
        ],
    }
    results = {}
    for name, members in groups.items():
        n = len(members)
        counts = {cell: sum(matrix[q.id][cell] for q in members) for cell in CELLS}
        results[name] = {
            "n": n,
            "cells": {
                cell: {
                    "correct": counts[cell],
                    "accuracy": counts[cell] / n if n else None,
                    "wilson_95": wilson_interval(counts[cell], n),
                }
                for cell in CELLS
            },
        }

    contrasts = []
    for left, right in CONTRASTS:
        gains = sum(not matrix[q.id][left] and matrix[q.id][right] for q in questions)
        losses = sum(matrix[q.id][left] and not matrix[q.id][right] for q in questions)
        both = sum(matrix[q.id][left] and matrix[q.id][right] for q in questions)
        neither = len(questions) - gains - losses - both
        contrasts.append({
            "from": left,
            "to": right,
            "gains": gains,
            "losses": losses,
            "both_correct": both,
            "both_incorrect": neither,
            "delta_percentage_points": 100 * (gains - losses) / len(questions),
            "mcnemar_exact_p": exact_mcnemar(gains, losses),
        })
    for contrast, adjusted in zip(
        contrasts, holm_adjust([c["mcnemar_exact_p"] for c in contrasts]), strict=True
    ):
        contrast["holm_adjusted_p"] = adjusted
    return {"groups": results, "contrasts": contrasts}


def markdown(analysis: dict) -> str:
    lines = [
        "# Paired experiment analysis",
        "",
        "Correctness is paired by question, not treated as 200 independent observations.",
        "",
        "| Subset | Questions | A | B | C | D |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for name, group in analysis["groups"].items():
        n = group["n"]
        values = [f'{group["cells"][cell]["correct"]}/{n}' for cell in CELLS]
        label = name.replace("_", " ").capitalize()
        lines.append(f"| {label} | {n} | " + " | ".join(values) + " |")
    lines += [
        "",
        "## Overall accuracy (exploratory Wilson 95% intervals)",
        "",
        "| Cell | Accuracy | Wilson 95% interval |",
        "|---|---:|---:|",
    ]
    for cell, item in analysis["groups"]["overall"]["cells"].items():
        low, high = item["wilson_95"]
        lines.append(f'| {cell} | {item["accuracy"]:.1%} | {low:.1%}–{high:.1%} |')
    lines += [
        "",
        "## Paired contrasts (exact two-sided McNemar test)",
        "",
        "| Contrast | Gains | Losses | Delta (pp) | Raw p | Holm p |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for item in analysis["contrasts"]:
        lines.append(
            f'| {item["from"]} → {item["to"]} | {item["gains"]} | {item["losses"]} | '
            f'{item["delta_percentage_points"]:+.1f} | {item["mcnemar_exact_p"]:.4f} | '
            f'{item["holm_adjusted_p"]:.4f} |'
        )
    lines += [
        "",
        "Gains and losses are discordant question-level pairs. Holm correction covers all four",
        "contrasts. These are exploratory comparisons on a designed benchmark, not estimates",
        "of performance on a representative random sample. A single generation per cell does",
        "not establish between-run variability, and a nonsignificant result is not equivalence.",
    ]
    return "\n".join(lines) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=Path("results/primary_correctness.csv"))
    parser.add_argument("--benchmark", type=Path, default=Path("benchmark/questions.jsonl"))
    parser.add_argument(
        "--json-output", type=Path, default=Path("data/processed/primary_analysis.json")
    )
    parser.add_argument(
        "--markdown-output", type=Path, default=Path("data/processed/primary_analysis.md")
    )
    args = parser.parse_args()
    try:
        questions = load_questions(args.benchmark)
        analysis = analyze(load_matrix(args.input, questions), questions)
    except (OSError, ValueError) as exc:
        raise SystemExit(f"Analysis failed: {exc}") from None
    rendered = markdown(analysis)
    for path, content in (
        (args.json_output, json.dumps(analysis, indent=2) + "\n"),
        (args.markdown_output, rendered),
    ):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
    print(rendered)


if __name__ == "__main__":
    main()
