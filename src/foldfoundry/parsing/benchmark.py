"""Benchmark parser model candidates with deterministic scoring."""

import json
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from foldfoundry.config import provider_api_key
from foldfoundry.io.fasta import FastaRecord
from foldfoundry.parsing.adapters import ModelParseResult, ParseContext, ParserModelAdapter

DEFAULT_BENCHMARK_LOG_DIR = Path(".foldfoundry") / "benchmarks"


@dataclass(frozen=True, slots=True)
class CandidateScore:
    """Deterministic score for one model candidate."""

    valid: bool
    score: float
    errors: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class BenchmarkRecord:
    """One benchmark run record."""

    request: str
    candidates: dict[str, dict[str, Any]]
    selected: str | None

    def to_json(self) -> dict[str, Any]:
        """Return a JSON-serializable benchmark record."""
        return {
            "timestamp": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
            "request": self.request,
            "candidates": self.candidates,
            "selected": self.selected,
        }


def run_benchmark(
    request: str,
    *,
    records: list[FastaRecord],
    adapters: list[ParserModelAdapter],
    benchmark_log: Path | None = None,
    include_raw_model_output: bool = False,
) -> BenchmarkRecord:
    """Run parser adapters, score candidates, and append one JSONL record."""
    context = ParseContext(records=tuple(records))
    candidates: dict[str, dict[str, Any]] = {}
    selected: str | None = None
    selected_score = -1.0
    for adapter in adapters:
        result = adapter.parse_request(request, context)
        candidate_score = score_parse_result(result, records=records, request=request)
        candidates[adapter.name] = _candidate_record(
            result,
            candidate_score,
            records=records,
            include_raw_model_output=include_raw_model_output,
        )
        if candidate_score.valid and candidate_score.score > selected_score:
            selected = adapter.name
            selected_score = candidate_score.score
    record = BenchmarkRecord(request=request, candidates=candidates, selected=selected)
    append_benchmark_record(record, benchmark_log=benchmark_log)
    if selected is None:
        raise ValueError(_all_invalid_message(candidates))
    return record


def score_parse_result(
    result: ModelParseResult,
    *,
    records: list[FastaRecord],
    request: str,
) -> CandidateScore:
    """Score one model candidate with deterministic, inspectable criteria."""
    errors = list(result.validation_errors)
    spec = result.candidate
    if spec is None:
        return CandidateScore(valid=False, score=0.0, errors=tuple(errors))

    score = 0.5
    expected_sequences = {record.sequence for record in records}
    candidate_sequences = {entry.sequence for entry in spec.sequence_registry}
    if expected_sequences.issubset(candidate_sequences):
        score += 0.2
    else:
        errors.append("candidate does not include all user-provided sequences")

    invented = [
        entry.id
        for entry in spec.sequence_registry
        if entry.sequence not in expected_sequences and entry.source != "resolved"
    ]
    if invented:
        errors.append(
            "candidate includes invented or untrusted raw sequences: " + ", ".join(invented)
        )
    else:
        score += 0.1

    lowered = request.lower()
    ambiguous_request = any(term in lowered for term in ("connect", "attach", "combine", "join"))
    explicit_fusion = "fusion" in lowered or "fused" in lowered or "fuse" in lowered
    if explicit_fusion and spec.assembly == "fusion":
        score += 0.1
    elif not explicit_fusion and spec.assembly == "separate_chains":
        score += 0.05

    if ambiguous_request and not explicit_fusion:
        if spec.assembly != "separate_chains":
            errors.append("ambiguous connection language silently selected fusion")
        elif spec.ambiguous or spec.warnings:
            score += 0.05
        else:
            errors.append("ambiguous connection language was not marked ambiguous")
    if result.tokens:
        score += 0.02
    return CandidateScore(valid=not errors, score=min(score, 1.0), errors=tuple(errors))


def append_benchmark_record(
    record: BenchmarkRecord,
    *,
    benchmark_log: Path | None = None,
) -> Path:
    """Append one benchmark record to JSONL without secret material."""
    path = benchmark_log or _default_benchmark_log()
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record.to_json(), sort_keys=True) + "\n")
    return path


def _candidate_record(
    result: ModelParseResult,
    score: CandidateScore,
    *,
    records: list[FastaRecord],
    include_raw_model_output: bool = False,
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "valid": score.valid,
        "score": score.score,
        "errors": list(score.errors),
        "tokens": result.tokens,
        "latency_seconds": result.latency_seconds,
        "provider": result.provider,
        "model": result.model,
    }
    if include_raw_model_output:
        payload["raw_model_output"] = _redact_sensitive_text(
            result.raw_output,
            records=records,
            provider=result.provider,
        )
    return payload


def _redact_sensitive_text(
    text: str,
    *,
    records: list[FastaRecord],
    provider: str,
) -> str:
    redacted = text
    for record in records:
        if record.sequence:
            redacted = redacted.replace(record.sequence, "[REDACTED_SEQUENCE]")
    try:
        secret = provider_api_key(provider)
    except ValueError:
        secret = None
    if secret:
        redacted = redacted.replace(secret, "[REDACTED_SECRET]")
    return redacted


def _all_invalid_message(candidates: dict[str, dict[str, Any]]) -> str:
    details: list[str] = []
    for name, candidate in candidates.items():
        errors = candidate.get("errors", [])
        if isinstance(errors, list) and errors:
            details.append(f"{name}: {'; '.join(str(error) for error in errors)}")
        else:
            details.append(f"{name}: invalid candidate")
    return "no valid parser candidates; " + " | ".join(details)


def _default_benchmark_log() -> Path:
    stamp = datetime.now(UTC).strftime("%Y%m%d")
    return DEFAULT_BENCHMARK_LOG_DIR / f"{stamp}.jsonl"
