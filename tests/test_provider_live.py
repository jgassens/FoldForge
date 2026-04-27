"""Opt-in live provider smoke tests for parser benchmarking."""

import pytest

from foldfoundry.config import provider_api_key, provider_model, provider_setup_message
from foldfoundry.io.fasta import FastaRecord
from foldfoundry.parsing.adapters import (
    DEFAULT_DEEPSEEK_MODEL,
    DEFAULT_OPENAI_MODEL,
    DeepSeekParserAdapter,
    GPTNanoParserAdapter,
    ParseContext,
    ParserModelAdapter,
)
from foldfoundry.parsing.benchmark import score_parse_result

pytestmark = pytest.mark.provider_live


def test_provider_live_fusion_prompt_for_configured_providers() -> None:
    records = _toy_records()
    for adapter in _configured_adapters():
        result = adapter.parse_request(
            "Fuse AFFIBODY to CARGO with GGGGSx3.",
            ParseContext(records=tuple(records)),
        )
        assert result.candidate is not None, (
            f"{adapter.name} returned invalid candidate: {result.validation_errors}"
        )
        score = score_parse_result(result, records=records, request="Fuse AFFIBODY to CARGO.")
        assert score.valid, f"{adapter.name} candidate failed scoring: {score.errors}"
        assert result.candidate.assembly == "fusion"
        assert any(
            segment.type == "linker" and segment.pattern == "GGGGSx3"
            for chain in result.candidate.chains
            for segment in chain.segments
        )


def test_provider_live_ambiguous_connect_prompt_for_configured_providers() -> None:
    records = _toy_records()
    for adapter in _configured_adapters():
        result = adapter.parse_request(
            "Connect AFFIBODY and CARGO.",
            ParseContext(records=tuple(records)),
        )
        assert result.candidate is not None, (
            f"{adapter.name} returned invalid candidate: {result.validation_errors}"
        )
        score = score_parse_result(
            result,
            records=records,
            request="Connect AFFIBODY and CARGO.",
        )
        assert score.valid, f"{adapter.name} candidate failed scoring: {score.errors}"
        assert result.candidate.assembly == "separate_chains"
        assert result.candidate.ambiguous or result.candidate.warnings


def _configured_adapters() -> list[ParserModelAdapter]:
    adapters: list[ParserModelAdapter] = []
    if provider_api_key("deepseek"):
        adapters.append(
            DeepSeekParserAdapter(
                model=provider_model("deepseek", default=DEFAULT_DEEPSEEK_MODEL),
            )
        )
    if provider_api_key("openai"):
        adapters.append(
            GPTNanoParserAdapter(
                model=provider_model("openai", default=DEFAULT_OPENAI_MODEL),
            )
        )
    if not adapters:
        pytest.skip(
            "provider-live smoke requires "
            f"{provider_setup_message('deepseek')} or {provider_setup_message('openai')}"
        )
    return adapters


def _toy_records() -> list[FastaRecord]:
    return [
        FastaRecord(
            id="AFFIBODY",
            description="AFFIBODY",
            sequence="VDNKFNKELRQAFYELHLPNLNEEQRNAFIQSLKDDPSQSANLLAEAKKLNDAQAPK",
        ),
        FastaRecord(
            id="CARGO",
            description="CARGO",
            sequence="ACDEFGHIKLMNPQRSTVWYACDEFGHIKLMNPQRSTVWY",
        ),
    ]
