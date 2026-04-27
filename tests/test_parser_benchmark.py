"""Tests for parser adapters and deterministic benchmarking."""

import json
from pathlib import Path
from typing import Any

import pytest

import foldfoundry.parsing.adapters as adapters_module
from foldfoundry.io.fasta import FastaRecord
from foldfoundry.parsing.adapters import (
    DeepSeekParserAdapter,
    GPTNanoParserAdapter,
    MockParserAdapter,
    ParseContext,
)
from foldfoundry.parsing.benchmark import run_benchmark, score_parse_result


def test_mock_parser_adapter_returns_valid_candidate() -> None:
    adapter = MockParserAdapter(name="deepseek", model="fake-model")

    result = adapter.parse_request(
        "model these as separate chains",
        ParseContext(records=(FastaRecord(id="A", description="A", sequence="MKT"),)),
    )

    assert result.candidate is not None
    assert result.model == "fake-model"
    assert result.validation_errors == ()


def test_mock_parser_adapter_reports_malformed_json() -> None:
    adapter = MockParserAdapter(name="gpt_nano", output="{not json")

    result = adapter.parse_request("bad", ParseContext())

    assert result.candidate is None
    assert "invalid JSON" in result.validation_errors[0]


def test_parser_normalizes_model_sequence_registry_record_id_and_length() -> None:
    adapter = MockParserAdapter(
        name="deepseek",
        output={
            "version": 1,
            "name": "candidate",
            "assembly": "separate_chains",
            "sequence_registry": [
                {
                    "id": "SEQ_1",
                    "record_id": "AFFIBODY",
                    "sequence": "MKT",
                    "source": "user",
                    "verified": True,
                    "length": 3,
                }
            ],
            "chains": [{"id": "A", "segments": [{"type": "user_sequence", "ref": "SEQ_1"}]}],
            "ambiguous": False,
            "warnings": [],
        },
    )

    result = adapter.parse_request("model this", ParseContext())

    assert result.candidate is not None
    assert result.candidate.sequence_registry[0].provenance == {"record_id": "AFFIBODY"}


def test_scoring_flags_model_output_that_invents_raw_sequences() -> None:
    adapter = MockParserAdapter(
        name="gpt_nano",
        output={
            "name": "invented",
            "sequence_registry": [
                {"id": "SEQ_1", "sequence": "MKT", "source": "user", "verified": True},
                {"id": "SEQ_X", "sequence": "ACD", "source": "auto", "verified": False},
            ],
            "chains": [{"id": "A", "segments": [{"type": "user_sequence", "ref": "SEQ_1"}]}],
        },
    )
    result = adapter.parse_request(
        "model user sequence",
        ParseContext(records=(FastaRecord(id="A", description="A", sequence="MKT"),)),
    )

    score = score_parse_result(
        result,
        records=[FastaRecord(id="A", description="A", sequence="MKT")],
        request="model user sequence",
    )

    assert not score.valid
    assert "invented" in score.errors[0]


def test_run_benchmark_writes_jsonl_record(tmp_path: Path) -> None:
    log = tmp_path / "benchmarks.jsonl"
    records = [FastaRecord(id="A", description="A", sequence="MKT")]

    benchmark = run_benchmark(
        "model fusion",
        records=records,
        adapters=[
            MockParserAdapter(name="deepseek", model="fake-deepseek"),
            MockParserAdapter(name="gpt_nano", model="fake-gpt"),
        ],
        benchmark_log=log,
    )

    line = json.loads(log.read_text(encoding="utf-8").splitlines()[0])
    assert benchmark.selected in {"deepseek", "gpt_nano"}
    assert line["candidates"]["deepseek"]["model"] == "fake-deepseek"
    assert "api" not in json.dumps(line).lower()


def test_benchmark_selects_deepseek_when_gpt_nano_invalid(tmp_path: Path) -> None:
    records = [FastaRecord(id="A", description="A", sequence="MKT")]

    benchmark = run_benchmark(
        "model this sequence",
        records=records,
        adapters=[
            MockParserAdapter(name="deepseek", output=_candidate_payload("MKT")),
            MockParserAdapter(name="gpt_nano", output="{not json"),
        ],
        benchmark_log=tmp_path / "benchmark.jsonl",
    )

    assert benchmark.selected == "deepseek"
    assert benchmark.candidates["gpt_nano"]["valid"] is False


def test_benchmark_selects_gpt_nano_when_deepseek_invalid(tmp_path: Path) -> None:
    records = [FastaRecord(id="A", description="A", sequence="MKT")]

    benchmark = run_benchmark(
        "model this sequence",
        records=records,
        adapters=[
            MockParserAdapter(name="deepseek", output="{not json"),
            MockParserAdapter(name="gpt_nano", output=_candidate_payload("MKT")),
        ],
        benchmark_log=tmp_path / "benchmark.jsonl",
    )

    assert benchmark.selected == "gpt_nano"
    assert benchmark.candidates["deepseek"]["valid"] is False


def test_benchmark_selects_higher_scoring_valid_candidate(tmp_path: Path) -> None:
    records = [FastaRecord(id="A", description="A", sequence="MKT")]

    benchmark = run_benchmark(
        "model fusion",
        records=records,
        adapters=[
            MockParserAdapter(
                name="deepseek",
                output=_candidate_payload("MKT", assembly="separate_chains"),
            ),
            MockParserAdapter(name="gpt_nano", output=_candidate_payload("MKT", assembly="fusion")),
        ],
        benchmark_log=tmp_path / "benchmark.jsonl",
    )

    assert benchmark.selected == "gpt_nano"
    assert benchmark.candidates["gpt_nano"]["score"] > benchmark.candidates["deepseek"]["score"]


def test_benchmark_score_prefers_better_ambiguity_handling_over_cost_hint(
    tmp_path: Path,
) -> None:
    records = [FastaRecord(id="A", description="A", sequence="MKT")]

    benchmark = run_benchmark(
        "connect these proteins",
        records=records,
        adapters=[
            MockParserAdapter(
                name="deepseek",
                model="cheap-fake-model",
                output=_candidate_payload("MKT", ambiguous=False),
            ),
            MockParserAdapter(
                name="gpt_nano",
                model="costlier-fake-model",
                output=_candidate_payload("MKT", ambiguous=True),
            ),
        ],
        benchmark_log=tmp_path / "benchmark.jsonl",
    )

    assert benchmark.selected == "gpt_nano"


def test_benchmark_raises_when_all_candidates_invalid_and_preserves_errors(
    tmp_path: Path,
) -> None:
    log = tmp_path / "benchmark.jsonl"

    with pytest.raises(ValueError, match="no valid parser candidates") as exc:
        run_benchmark(
            "model bad output",
            records=[FastaRecord(id="A", description="A", sequence="MKT")],
            adapters=[
                MockParserAdapter(name="deepseek", output="{not json"),
                MockParserAdapter(name="gpt_nano", output=[]),
            ],
            benchmark_log=log,
        )

    assert "invalid JSON" in str(exc.value)
    assert "model output must be a JSON object" in str(exc.value)
    record = json.loads(log.read_text(encoding="utf-8").splitlines()[0])
    assert record["selected"] is None
    assert record["candidates"]["deepseek"]["valid"] is False


def test_benchmark_default_log_path_and_api_key_redaction(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("DeepSeek_API", "deepseek-secret-value")
    monkeypatch.setenv("OpenAI_API", "openai-secret-value")

    run_benchmark(
        "model this sequence",
        records=[FastaRecord(id="A", description="A", sequence="MKT")],
        adapters=[MockParserAdapter(name="deepseek", output=_candidate_payload("MKT"))],
    )

    logs = list((tmp_path / ".foldfoundry" / "benchmarks").glob("*.jsonl"))
    assert len(logs) == 1
    log_text = logs[0].read_text(encoding="utf-8")
    assert "deepseek-secret-value" not in log_text
    assert "openai-secret-value" not in log_text


def test_benchmark_log_omits_raw_model_output_and_private_sequences_by_default(
    tmp_path: Path,
) -> None:
    log = tmp_path / "benchmark.jsonl"
    private_sequence = "MKTSECRET"

    run_benchmark(
        "model this private sequence",
        records=[FastaRecord(id="PRIVATE", description="PRIVATE", sequence=private_sequence)],
        adapters=[MockParserAdapter(name="deepseek", output=_candidate_payload(private_sequence))],
        benchmark_log=log,
    )

    log_text = log.read_text(encoding="utf-8")
    assert "raw_model_output" not in log_text
    assert private_sequence not in log_text


def test_benchmark_log_can_include_redacted_raw_model_output(
    tmp_path: Path,
) -> None:
    log = tmp_path / "benchmark.jsonl"
    private_sequence = "MKTSECRET"

    run_benchmark(
        "model this private sequence",
        records=[FastaRecord(id="PRIVATE", description="PRIVATE", sequence=private_sequence)],
        adapters=[MockParserAdapter(name="deepseek", output=_candidate_payload(private_sequence))],
        benchmark_log=log,
        include_raw_model_output=True,
    )

    record = json.loads(log.read_text(encoding="utf-8").splitlines()[0])
    raw_output = record["candidates"]["deepseek"]["raw_model_output"]
    assert "[REDACTED_SEQUENCE]" in raw_output
    assert private_sequence not in raw_output


def test_benchmark_accepts_explicit_mixed_fusion_plus_separate_candidate(
    tmp_path: Path,
) -> None:
    records = [
        FastaRecord(id="AFFIBODY", description="AFFIBODY", sequence="MKT"),
        FastaRecord(id="CARGO", description="CARGO", sequence="ACD"),
    ]

    benchmark = run_benchmark(
        "HER2 fused to affibody, plus separate cargo",
        records=records,
        adapters=[
            MockParserAdapter(
                name="gpt_nano",
                output={
                    "version": 1,
                    "name": "mixed_candidate",
                    "assembly": "fusion",
                    "sequence_registry": [
                        {
                            "id": "SEQ_HER2",
                            "sequence": "HHH",
                            "source": "resolved",
                            "verified": True,
                        },
                        {
                            "id": "SEQ_AFFIBODY",
                            "sequence": "MKT",
                            "source": "user",
                            "verified": True,
                        },
                        {
                            "id": "SEQ_CARGO",
                            "sequence": "ACD",
                            "source": "user",
                            "verified": True,
                        },
                    ],
                    "chains": [
                        {
                            "id": "A",
                            "segments": [
                                {"type": "resolved", "ref": "SEQ_HER2"},
                                {"type": "linker", "pattern": "GGGGSx1"},
                                {"type": "user_sequence", "ref": "SEQ_AFFIBODY"},
                            ],
                        },
                        {
                            "id": "B",
                            "segments": [{"type": "user_sequence", "ref": "SEQ_CARGO"}],
                        },
                    ],
                },
            )
        ],
        benchmark_log=tmp_path / "benchmark.jsonl",
    )

    assert benchmark.selected == "gpt_nano"
    assert benchmark.candidates["gpt_nano"]["valid"] is True


def test_deepseek_adapter_uses_bounded_settings_and_parses_response(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(adapters_module, "provider_api_key", lambda provider: "test-secret")

    def fake_post_json(url: str, payload: dict[str, Any], *, api_key: str) -> dict[str, Any]:
        assert url == "https://api.deepseek.com/chat/completions"
        assert api_key == "test-secret"
        assert payload["model"] == "fake-deepseek"
        assert payload["temperature"] == 0
        assert payload["stream"] is False
        assert payload["max_tokens"] <= 1200
        return {
            "choices": [{"message": {"content": json.dumps(_candidate_payload("MKT"))}}],
            "usage": {"prompt_tokens": 3, "completion_tokens": 5, "total_tokens": 8},
        }

    monkeypatch.setattr(adapters_module, "_post_json", fake_post_json)

    result = DeepSeekParserAdapter(model="fake-deepseek").parse_request(
        "model this sequence",
        ParseContext(records=(FastaRecord(id="A", description="A", sequence="MKT"),)),
    )

    assert result.candidate is not None
    assert result.tokens == {"input": 3, "output": 5, "total": 8}
    assert result.latency_seconds is not None


def test_gpt_nano_adapter_uses_bounded_settings_and_parses_response(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(adapters_module, "provider_api_key", lambda provider: "test-secret")

    def fake_post_json(url: str, payload: dict[str, Any], *, api_key: str) -> dict[str, Any]:
        assert url == "https://api.openai.com/v1/responses"
        assert api_key == "test-secret"
        assert payload["model"] == "fake-openai"
        assert payload["temperature"] == 0
        assert payload["stream"] is False
        assert payload["max_output_tokens"] <= 1200
        return {
            "output": [{"content": [{"text": json.dumps(_candidate_payload("MKT"))}]}],
            "usage": {"input_tokens": 4, "output_tokens": 6, "total_tokens": 10},
        }

    monkeypatch.setattr(adapters_module, "_post_json", fake_post_json)

    result = GPTNanoParserAdapter(model="fake-openai").parse_request(
        "model this sequence",
        ParseContext(records=(FastaRecord(id="A", description="A", sequence="MKT"),)),
    )

    assert result.candidate is not None
    assert result.tokens == {"input": 4, "output": 6, "total": 10}
    assert result.latency_seconds is not None


def test_provider_adapter_missing_key_names_setup_vars(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(adapters_module, "provider_api_key", lambda provider: None)

    result = DeepSeekParserAdapter(model="fake-deepseek").parse_request(
        "model this", ParseContext()
    )

    assert result.candidate is None
    assert "DEEPSEEK_API_KEY" in result.validation_errors[0]
    assert "DeepSeek_API" in result.validation_errors[0]
    assert "secret" not in result.validation_errors[0].lower()


def test_post_json_retries_once_on_transient_url_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[float] = []

    class FakeResponse:
        def __enter__(self) -> "FakeResponse":
            return self

        def __exit__(self, *_args: object) -> None:
            return None

        def read(self) -> bytes:
            return b'{"ok": true}'

    def fake_urlopen(_request: object, *, timeout: float) -> FakeResponse:
        calls.append(timeout)
        if len(calls) == 1:
            raise adapters_module.urllib.error.URLError("temporary")
        return FakeResponse()

    monkeypatch.setattr(adapters_module.urllib.request, "urlopen", fake_urlopen)
    monkeypatch.setattr(adapters_module.time, "sleep", lambda _seconds: None)

    result = adapters_module._post_json(
        "https://example.test",
        {"hello": "world"},
        api_key="test-secret",
    )

    assert result == {"ok": True}
    assert calls == [20.0, 20.0]


def _candidate_payload(
    sequence: str,
    *,
    assembly: str = "separate_chains",
    ambiguous: bool = False,
) -> dict[str, object]:
    return {
        "version": 1,
        "name": "candidate",
        "assembly": assembly,
        "sequence_registry": [
            {
                "id": "SEQ_1",
                "sequence": sequence,
                "source": "user",
                "verified": True,
            }
        ],
        "chains": [{"id": "A", "segments": [{"type": "user_sequence", "ref": "SEQ_1"}]}],
        "ambiguous": ambiguous,
        "warnings": ["assembly language was ambiguous; defaulted to separate chains"]
        if ambiguous
        else [],
    }
