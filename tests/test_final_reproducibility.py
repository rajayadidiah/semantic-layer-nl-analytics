"""Regression tests for durable sessions, safe failures and paired evidence."""

import json
from pathlib import Path
from urllib.error import HTTPError

import pytest

from semantic_analytics.evaluation.benchmark import load_questions
from semantic_analytics.evaluation.paired import (
    analyze,
    exact_mcnemar,
    holm_adjust,
    load_matrix,
    wilson_interval,
)
from semantic_analytics.evaluation.session import open_checkpoint, read_records, run_checkpointed
from semantic_analytics.llm.baseline import OpenAIProvider, ProviderError


class RoutingProvider:
    def __init__(self):
        self.calls = []

    def complete(self, system: str, user: str) -> str:
        self.calls.append((system, user))
        return json.dumps({
            "status": "SQL",
            "sql": "SELECT service_type, COUNT(*) FROM canonical_trips GROUP BY service_type",
            "reason": None,
        })


class FailsAfterOne(RoutingProvider):
    def complete(self, system: str, user: str) -> str:
        if self.calls:
            raise ProviderError("simulated transient outage")
        return super().complete(system, user)


def test_resume_preserves_completed_records(con, tmp_path):
    question = next(q for q in load_questions() if q.id == "q01")
    identity = {"model_id": "test-model"}
    provider = FailsAfterOne()
    with pytest.raises(RuntimeError, match="q01/B failed"):
        run_checkpointed(con, [question], provider, tmp_path, identity, ("A", "B"))

    saved = read_records(tmp_path / "checkpoint.jsonl")
    assert len(saved) == 1
    assert saved[0].configuration == "A"
    assert not (tmp_path / "results.jsonl").exists()

    resumed = RoutingProvider()
    complete = run_checkpointed(con, [question], resumed, tmp_path, identity, ("A", "B"))
    assert len(resumed.calls) == 1
    assert len(complete) == 2
    assert complete[0] == saved[0]
    assert all(r.correct for r in complete)
    assert read_records(tmp_path / "results.jsonl") == complete

    no_calls = RoutingProvider()
    assert run_checkpointed(
        con, [question], no_calls, tmp_path, identity, ("A", "B")
    ) == complete
    assert not no_calls.calls


def test_checkpoint_rejects_changed_identity(tmp_path):
    assert open_checkpoint(tmp_path, {"model_id": "first"}) == []
    with pytest.raises(ValueError, match="Run identity changed"):
        open_checkpoint(tmp_path, {"model_id": "second"})


def test_checkpoint_rejects_orphaned_output(tmp_path):
    (tmp_path / "results.jsonl").write_text("")
    with pytest.raises(ValueError, match="no matching run metadata"):
        open_checkpoint(tmp_path, {"model_id": "test"})


def test_safe_provider_http_error_without_retry(monkeypatch):
    import semantic_analytics.llm.baseline as baseline

    monkeypatch.setenv("OPENAI_API_KEY", "test-secret")
    monkeypatch.setenv("OPENAI_MODEL", "test-model")
    requests = []

    def fail(request, timeout):
        requests.append(request)
        raise HTTPError(request.full_url, 429, "secret response", {}, None)

    monkeypatch.setattr(baseline, "urlopen", fail)
    with pytest.raises(ProviderError, match="HTTP 429") as exc:
        OpenAIProvider().complete("system", "user")
    assert len(requests) == 1
    assert "test-secret" not in str(exc.value)
    assert "secret response" not in str(exc.value)


def test_exact_paired_math():
    assert exact_mcnemar(0, 0) == 1.0
    assert exact_mcnemar(13, 2) == pytest.approx(0.00738525390625)
    assert exact_mcnemar(0, 2) == 0.5
    assert holm_adjust([0.00738525390625, 0.0224609375, 1.0, 0.5]) == pytest.approx(
        [0.029541015625, 0.0673828125, 1.0, 1.0]
    )
    assert wilson_interval(50, 50)[1] == pytest.approx(1.0)
    assert wilson_interval(0, 0) is None


def test_primary_evidence_matches_report():
    questions = load_questions()
    matrix = load_matrix(Path("results/primary_correctness.csv"), questions)
    analysis = analyze(matrix, questions)
    assert len(matrix) == 50
    overall = analysis["groups"]["overall"]["cells"]
    assert [overall[cell]["correct"] for cell in "ABCD"] == [37, 48, 37, 46]
    assert analysis["groups"]["semantic"]["n"] == 11
    semantic = analysis["groups"]["semantic"]["cells"]
    assert [semantic[cell]["correct"] for cell in "ABCD"] == [0, 11, 0, 9]
    other = analysis["groups"]["nonsemantic_answerable"]["cells"]
    assert [other[cell]["correct"] for cell in "ABCD"] == [29, 29, 29, 29]
    assert analysis["contrasts"][0]["holm_adjusted_p"] < 0.05
    assert analysis["contrasts"][1]["holm_adjusted_p"] > 0.05


def test_rejects_incomplete_paired_evidence(tmp_path):
    question = next(q for q in load_questions() if q.id == "q01")
    path = tmp_path / "partial.jsonl"
    path.write_text("")
    with pytest.raises(ValueError, match="every question"):
        load_matrix(path, [question])


def test_rejects_duplicate_paired_evidence(tmp_path):
    question = next(q for q in load_questions() if q.id == "q01")
    path = tmp_path / "duplicate.csv"
    path.write_text("question_id,A,B,C,D\nq01,1,1,1,1\nq01,1,1,1,1\n")
    with pytest.raises(ValueError, match="Duplicate observation"):
        load_matrix(path, [question])


def test_checkpoint_metadata_does_not_contain_credentials(tmp_path):
    identity = {"model_id": "test", "request_settings": {"automatic_retries": 0}}
    open_checkpoint(tmp_path, identity)
    metadata = json.loads((tmp_path / "metadata.json").read_text())
    assert metadata["identity"] == identity
    assert "created_utc" in metadata
