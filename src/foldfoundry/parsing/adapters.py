"""Parser model adapter interfaces and provider implementations."""

import json
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import Any, Protocol

from pydantic import ValidationError

from foldfoundry.config import provider_api_key, provider_setup_message
from foldfoundry.io.fasta import FastaRecord
from foldfoundry.models import FoldSpec

DEFAULT_OPENAI_MODEL = "gpt-5.4-nano"
DEFAULT_DEEPSEEK_MODEL = "deepseek-chat"
PROVIDER_MAX_OUTPUT_TOKENS = 1200
PROVIDER_TIMEOUT_SECONDS = 20.0
PROVIDER_MAX_RETRIES = 1


@dataclass(frozen=True, slots=True)
class ParseContext:
    """Context available to parser model adapters."""

    records: tuple[FastaRecord, ...] = ()
    allow_auto_sequence: bool = False


@dataclass(frozen=True, slots=True)
class ModelParseResult:
    """Structured output from one parser model adapter."""

    provider: str
    model: str
    raw_output: str
    candidate: FoldSpec | None = None
    validation_errors: tuple[str, ...] = ()
    tokens: dict[str, int] = field(default_factory=dict)
    latency_seconds: float | None = None


class ParserModelAdapter(Protocol):
    """Shared parser adapter interface."""

    name: str
    model: str

    def parse_request(self, request: str, context: ParseContext) -> ModelParseResult:
        """Parse a plain-language request into a FoldSpec candidate."""
        ...


class MockParserAdapter:
    """Deterministic parser adapter for tests and offline benchmarking."""

    def __init__(
        self,
        *,
        name: str,
        model: str = "mock-model",
        output: dict[str, Any] | str | None = None,
    ) -> None:
        self.name = name
        self.model = model
        self._output = output

    def parse_request(self, request: str, context: ParseContext) -> ModelParseResult:
        """Return a deterministic candidate without provider calls."""
        started = time.perf_counter()
        output = self._output if self._output is not None else _mock_candidate(request, context)
        raw_output = output if isinstance(output, str) else json.dumps(output)
        candidate, errors = _parse_candidate(raw_output)
        return ModelParseResult(
            provider=self.name,
            model=self.model,
            raw_output=raw_output,
            candidate=candidate,
            validation_errors=tuple(errors),
            latency_seconds=time.perf_counter() - started,
        )


class DeepSeekParserAdapter:
    """DeepSeek parser adapter using an env-gated API key."""

    name = "deepseek"

    def __init__(self, *, model: str = DEFAULT_DEEPSEEK_MODEL) -> None:
        self.model = model

    def parse_request(self, request: str, context: ParseContext) -> ModelParseResult:
        """Call DeepSeek chat completions and parse the JSON response."""
        api_key = provider_api_key("deepseek")
        if api_key is None:
            return _missing_key_result(self.name, self.model)
        started = time.perf_counter()
        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": _system_prompt()},
                {"role": "user", "content": _user_prompt(request, context)},
            ],
            "max_tokens": PROVIDER_MAX_OUTPUT_TOKENS,
            "stream": False,
            "temperature": 0,
        }
        loaded = _post_json(
            "https://api.deepseek.com/chat/completions",
            payload,
            api_key=api_key,
        )
        raw_output = _deepseek_text(loaded)
        candidate, errors = _parse_candidate(raw_output)
        return ModelParseResult(
            provider=self.name,
            model=self.model,
            raw_output=raw_output,
            candidate=candidate,
            validation_errors=tuple(errors),
            tokens=_usage_tokens(loaded.get("usage")),
            latency_seconds=time.perf_counter() - started,
        )


class GPTNanoParserAdapter:
    """OpenAI GPT-Nano parser adapter using an env-gated API key."""

    name = "gpt_nano"

    def __init__(self, *, model: str = DEFAULT_OPENAI_MODEL) -> None:
        self.model = model

    def parse_request(self, request: str, context: ParseContext) -> ModelParseResult:
        """Call OpenAI Responses API and parse the JSON response."""
        api_key = provider_api_key("openai")
        if api_key is None:
            return _missing_key_result(self.name, self.model)
        started = time.perf_counter()
        payload = {
            "model": self.model,
            "input": [
                {"role": "system", "content": _system_prompt()},
                {"role": "user", "content": _user_prompt(request, context)},
            ],
            "max_output_tokens": PROVIDER_MAX_OUTPUT_TOKENS,
            "stream": False,
            "temperature": 0,
        }
        loaded = _post_json("https://api.openai.com/v1/responses", payload, api_key=api_key)
        raw_output = _openai_text(loaded)
        candidate, errors = _parse_candidate(raw_output)
        return ModelParseResult(
            provider=self.name,
            model=self.model,
            raw_output=raw_output,
            candidate=candidate,
            validation_errors=tuple(errors),
            tokens=_usage_tokens(loaded.get("usage")),
            latency_seconds=time.perf_counter() - started,
        )


def _mock_candidate(request: str, context: ParseContext) -> dict[str, Any]:
    registry = [
        {
            "id": f"SEQ_{index + 1}",
            "sequence": record.sequence,
            "source": "user",
            "verified": True,
            "provenance": {"record_id": record.id},
        }
        for index, record in enumerate(context.records)
    ]
    assembly = (
        "fusion" if "fusion" in request.lower() or "fused" in request.lower() else "separate_chains"
    )
    if assembly == "fusion":
        segments: list[dict[str, str]] = []
        for index, entry in enumerate(registry):
            if index > 0:
                segments.append({"type": "linker", "pattern": "GGGGSx3"})
            segments.append({"type": "user_sequence", "ref": str(entry["id"])})
        chains = [{"id": "A", "segments": segments}]
    else:
        chains = [
            {
                "id": chr(ord("A") + index),
                "segments": [{"type": "user_sequence", "ref": entry["id"]}],
            }
            for index, entry in enumerate(registry)
        ]
    return {
        "version": 1,
        "name": "mock_parse",
        "assembly": assembly,
        "sequence_registry": registry,
        "chains": chains,
        "ambiguous": False,
        "warnings": [],
    }


def _parse_candidate(raw_output: str) -> tuple[FoldSpec | None, list[str]]:
    try:
        loaded = json.loads(raw_output)
    except json.JSONDecodeError as exc:
        return None, [f"invalid JSON: {exc}"]
    if not isinstance(loaded, dict):
        return None, ["model output must be a JSON object"]
    for wrapper_key in ("foldspec", "candidate", "draft"):
        wrapped = loaded.get(wrapper_key)
        if isinstance(wrapped, dict):
            loaded = wrapped
            break
    loaded = _normalize_model_payload(loaded)
    try:
        return FoldSpec.model_validate(loaded), []
    except ValidationError as exc:
        return None, [str(error["msg"]) for error in exc.errors()]
    except ValueError as exc:
        return None, [str(exc)]


def _missing_key_result(provider: str, model: str) -> ModelParseResult:
    return ModelParseResult(
        provider=provider,
        model=model,
        raw_output="",
        validation_errors=(provider_setup_message(provider),),
    )


def _normalize_model_payload(loaded: dict[str, Any]) -> dict[str, Any]:
    """Normalize harmless model syntax drift before strict FoldSpec validation."""
    registry = loaded.get("sequence_registry")
    if not isinstance(registry, list):
        return loaded
    for entry in registry:
        if not isinstance(entry, dict):
            continue
        provenance = entry.get("provenance")
        if not isinstance(provenance, dict):
            provenance = {}
        record_id = entry.pop("record_id", None)
        if isinstance(record_id, str) and "record_id" not in provenance:
            provenance["record_id"] = record_id
        entry.pop("length", None)
        if provenance:
            entry["provenance"] = provenance
    return loaded


def _post_json(url: str, payload: dict[str, Any], *, api_key: str) -> dict[str, Any]:
    body = json.dumps(payload).encode("utf-8")
    request = urllib.request.Request(
        url,
        data=body,
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    for attempt in range(PROVIDER_MAX_RETRIES + 1):
        try:
            with urllib.request.urlopen(request, timeout=PROVIDER_TIMEOUT_SECONDS) as response:
                loaded: Any = json.loads(response.read().decode("utf-8"))
            return loaded if isinstance(loaded, dict) else {}
        except urllib.error.HTTPError as exc:
            if attempt >= PROVIDER_MAX_RETRIES or exc.code not in {408, 429, 500, 502, 503, 504}:
                raise
            time.sleep(0.25)
        except urllib.error.URLError:
            if attempt >= PROVIDER_MAX_RETRIES:
                raise
            time.sleep(0.25)
    return {}


def _deepseek_text(loaded: dict[str, Any]) -> str:
    choices = loaded.get("choices")
    if not isinstance(choices, list) or not choices:
        return ""
    first = choices[0]
    if not isinstance(first, dict):
        return ""
    message = first.get("message")
    if not isinstance(message, dict):
        return ""
    content = message.get("content")
    return content if isinstance(content, str) else ""


def _openai_text(loaded: dict[str, Any]) -> str:
    output_text = loaded.get("output_text")
    if isinstance(output_text, str):
        return output_text
    output = loaded.get("output")
    if not isinstance(output, list):
        return ""
    parts: list[str] = []
    for item in output:
        if not isinstance(item, dict):
            continue
        content = item.get("content")
        if not isinstance(content, list):
            continue
        for part in content:
            if isinstance(part, dict) and isinstance(part.get("text"), str):
                parts.append(part["text"])
    return "".join(parts)


def _usage_tokens(usage: Any) -> dict[str, int]:
    if not isinstance(usage, dict):
        return {}
    tokens: dict[str, int] = {}
    for source, target in (
        ("prompt_tokens", "input"),
        ("completion_tokens", "output"),
        ("input_tokens", "input"),
        ("output_tokens", "output"),
        ("total_tokens", "total"),
    ):
        value = usage.get(source)
        if isinstance(value, int):
            tokens[target] = value
    return tokens


def _system_prompt() -> str:
    return (
        "Return only one JSON object for a FoldFoundry FoldSpec draft. "
        "Do not use markdown, comments, or wrapper keys such as draft/candidate. "
        "Required top-level fields are version, name, assembly, sequence_registry, "
        "chains, ambiguous, and warnings. version must be 1. assembly must be "
        "fusion or separate_chains. sequence_registry entries must use only the "
        "available sequence ids supplied by the user context, with the exact same "
        "sequence string, source='user', verified=true, and provenance.record_id. "
        "Do not put record_id or length directly on sequence_registry entries. "
        "Do not invent, mutate, summarize, truncate, or add raw protein sequences. "
        "A chain contains segments. User sequence segments look like "
        '{"type":"user_sequence","ref":"SEQ_1"}. Linker segments look like '
        '{"type":"linker","pattern":"GGGGSx3"}. For a fusion, create one '
        "chain with ordered sequence/linker/sequence segments. For ambiguous words "
        "such as connect, attach, combine, or join, you MUST default to "
        "separate_chains, set ambiguous=true, include a warning, and avoid linker "
        "segments unless the user explicitly says fusion or fused."
    )


def _user_prompt(request: str, context: ParseContext) -> str:
    ambiguous_connection = _has_ambiguous_connection_language(request)
    refs = [
        {
            "id": f"SEQ_{index + 1}",
            "sequence": record.sequence,
            "source": "user",
            "verified": True,
            "provenance": {"record_id": record.id},
        }
        for index, record in enumerate(context.records)
    ]
    return json.dumps(
        {
            "request": request,
            "deterministic_policies": {
                "ambiguous_connection_language": ambiguous_connection,
                "required_assembly_if_ambiguous_without_explicit_fusion": "separate_chains",
                "required_ambiguous_flag_if_ambiguous": True,
            },
            "available_sequence_registry_entries": refs,
            "foldspec_shape": {
                "version": 1,
                "name": "short_snake_case_name",
                "assembly": "fusion|separate_chains",
                "sequence_registry": refs,
                "chains": [
                    {
                        "id": "A",
                        "segments": [
                            {"type": "user_sequence", "ref": "SEQ_1"},
                            {"type": "linker", "pattern": "GGGGSx3"},
                            {"type": "user_sequence", "ref": "SEQ_2"},
                        ],
                    }
                ],
                "ambiguous": False,
                "warnings": [],
            },
        }
    )


def _has_ambiguous_connection_language(request: str) -> bool:
    lowered = request.lower()
    return (
        any(term in lowered for term in ("connect", "attach", "combine", "join"))
        and "fusion" not in lowered
        and "fused" not in lowered
        and "fuse" not in lowered
    )
