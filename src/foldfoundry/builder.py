"""Structure-builder layer for constructing FoldSpec jobs."""

import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Literal

from foldfoundry.io.fasta import FastaRecord
from foldfoundry.models import FoldSpec

AssemblyMode = Literal["auto", "separate", "separate_chains", "fusion"]
ResolvedAssembly = Literal["separate_chains", "fusion"]

DEFAULT_LINKER = "GGGGSx3"
_LINKER_RE = re.compile(r"^(?P<motif>[A-Z]+)(?:X(?P<count>[1-9][0-9]*))?$")


@dataclass(frozen=True, slots=True)
class BuildResult:
    """A constructed FoldSpec plus transparency warnings."""

    spec: FoldSpec
    warnings: tuple[str, ...]
    ambiguous: bool = False


@dataclass(frozen=True, slots=True)
class BuilderSequence:
    """Sequence selected for builder assembly with provenance."""

    id: str
    description: str
    sequence: str
    source: Literal["user", "resolved", "auto"] = "user"
    verified: bool = True
    provenance: dict[str, Any] | None = None


def expand_linker(syntax: str) -> str:
    """Expand linker syntax like GGGGSx3 into an amino-acid sequence."""
    normalized = syntax.strip().upper()
    match = _LINKER_RE.fullmatch(normalized)
    if match is None:
        raise ValueError("linker must look like GGGGS or GGGGSx3")
    motif = match.group("motif")
    repeat = int(match.group("count") or "1")
    invalid = sorted(set(motif) - set("ACDEFGHIKLMNPQRSTVWYX"))
    if invalid:
        joined = ", ".join(invalid)
        raise ValueError(f"linker contains invalid amino-acid symbols: {joined}")
    return motif * repeat


def build_fold_spec(
    request: str,
    records: Sequence[FastaRecord | BuilderSequence],
    *,
    mode: AssemblyMode = "auto",
    linker: str | None = None,
    allow_defaults: bool = False,
    name: str | None = None,
) -> BuildResult:
    """Build a backend-agnostic FoldSpec from user sequence records."""
    if not records:
        raise ValueError("at least one sequence is required")

    assembly, warnings, ambiguous = _resolve_mode(request, mode)
    job_name = name or _job_name_from_request(request)
    inputs = [_builder_sequence(record) for record in records]
    sequence_registry = _sequence_registry_entries(inputs)

    if assembly == "fusion" and len(inputs) > 1:
        if linker is None and allow_defaults:
            warnings.append(f"default linker {DEFAULT_LINKER} applied")
        linker_pattern = _resolve_linker(linker, allow_defaults=allow_defaults)
        segments: list[dict[str, str]] = []
        for index, entry in enumerate(sequence_registry):
            if index > 0 and linker_pattern is not None:
                segments.append({"type": "linker", "pattern": linker_pattern})
            segments.append({"type": _segment_type(inputs[index]), "ref": str(entry["id"])})
        chains = [{"id": "A", "type": "protein", "segments": segments}]
        linkers = (
            [{"id": "L1", "sequence": expand_linker(linker_pattern), "syntax": linker_pattern}]
            if linker_pattern is not None
            else []
        )
    else:
        chains = [
            {
                "id": _chain_id(index, record.id),
                "type": "protein",
                "segments": [
                    {"type": _segment_type(record), "ref": sequence_registry[index]["id"]}
                ],
            }
            for index, record in enumerate(inputs)
        ]
        linkers = []
        if assembly == "fusion":
            warnings.append("fusion requested with one sequence; kept as a single chain")

    spec = FoldSpec.model_validate(
        {
            "version": 1,
            "name": job_name,
            "backend": "alphafold3",
            "assembly": assembly,
            "seeds": [1],
            "run": {"mode": "export_only"},
            "sequence_registry": sequence_registry,
            "chains": chains,
            "linkers": linkers,
            "metadata": {
                "source": "structure_builder",
                "request": request,
                "warnings": warnings,
            },
            "backend_hints": {"preferred_export": "alphafoldserver"},
            "ambiguous": ambiguous,
            "warnings": warnings,
        }
    )
    return BuildResult(spec=spec, warnings=tuple(warnings), ambiguous=ambiguous)


def build_mixed_fold_spec(
    request: str,
    *,
    fusion_records: Sequence[FastaRecord | BuilderSequence],
    separate_records: Sequence[FastaRecord | BuilderSequence],
    linker: str | None = None,
    allow_defaults: bool = False,
    name: str | None = None,
) -> BuildResult:
    """Build a FoldSpec with one explicit fusion chain plus separate chains."""
    if len(fusion_records) < 2:
        raise ValueError(
            "unsupported mixed layout: fusion chain requires at least two sequence inputs. "
            'Try: "Fuse HER2 to AFFIBODY with GGGGSx3, and keep CARGO as a separate chain."'
        )
    if not separate_records:
        raise ValueError(
            "unsupported mixed layout: no separate chain input was identified. "
            'Try: "Fuse HER2 to AFFIBODY with GGGGSx3, and keep CARGO as a separate chain."'
        )

    warnings: list[str] = []
    if linker is None and allow_defaults:
        warnings.append(f"default linker {DEFAULT_LINKER} applied")
    linker_pattern = _resolve_linker(linker, allow_defaults=allow_defaults)
    job_name = name or _job_name_from_request(request)
    fusion_inputs = [_builder_sequence(record) for record in fusion_records]
    separate_inputs = [_builder_sequence(record) for record in separate_records]
    inputs = [*fusion_inputs, *separate_inputs]
    sequence_registry = _sequence_registry_entries(inputs)

    fusion_segments: list[dict[str, str]] = []
    for index, entry in enumerate(sequence_registry[: len(fusion_inputs)]):
        if index > 0 and linker_pattern is not None:
            fusion_segments.append({"type": "linker", "pattern": linker_pattern})
        fusion_segments.append(
            {"type": _segment_type(fusion_inputs[index]), "ref": str(entry["id"])}
        )

    chains = [{"id": "A", "type": "protein", "segments": fusion_segments}]
    for index, entry in enumerate(sequence_registry[len(fusion_inputs) :], start=1):
        record = separate_inputs[index - 1]
        chains.append(
            {
                "id": _chain_id(index, record.id),
                "type": "protein",
                "segments": [{"type": _segment_type(record), "ref": str(entry["id"])}],
            }
        )

    linkers = (
        [{"id": "L1", "sequence": expand_linker(linker_pattern), "syntax": linker_pattern}]
        if linker_pattern is not None
        else []
    )
    spec = FoldSpec.model_validate(
        {
            "version": 1,
            "name": job_name,
            "backend": "alphafold3",
            "assembly": "fusion",
            "seeds": [1],
            "run": {"mode": "export_only"},
            "sequence_registry": sequence_registry,
            "chains": chains,
            "linkers": linkers,
            "metadata": {
                "source": "structure_builder",
                "request": request,
                "warnings": warnings,
            },
            "backend_hints": {"preferred_export": "alphafoldserver"},
            "ambiguous": False,
            "warnings": warnings,
        }
    )
    return BuildResult(spec=spec, warnings=tuple(warnings), ambiguous=False)


def infer_sequence_queries(request: str) -> list[str]:
    """Infer named sequence lookup queries from a plain-language request."""
    cleaned = request.strip()
    cleaned = re.sub(r"\b(with|using)\s+ggggsx?\d+\b", "", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(
        r"\b(model|predict|make|build)\b",
        "",
        cleaned,
        flags=re.IGNORECASE,
    )
    cleaned = re.sub(
        r"\b(?:a\s+)?fusion\s+(?:between|of)\b",
        "",
        cleaned,
        flags=re.IGNORECASE,
    )
    cleaned = re.sub(
        r"\b(?:a\s+)?fusion\s+(?:to|with)\b",
        ";",
        cleaned,
        flags=re.IGNORECASE,
    )
    cleaned = re.sub(
        r"\b(?:fuse|fused|link|linked|connect|connected|attach|attached|join|joined)\s+"
        r"(?:to|with)\b",
        ";",
        cleaned,
        flags=re.IGNORECASE,
    )
    cleaned = re.sub(
        r"\b(?:combine|combined|complexed)\s+with\b",
        ";",
        cleaned,
        flags=re.IGNORECASE,
    )
    cleaned = re.sub(r"\s+(?:and|with|plus|\+)\s+", ";", cleaned, flags=re.IGNORECASE)
    queries = [_normalize_query(_strip_request_words(part)) for part in cleaned.split(";")]
    return [query for query in queries if query]


def format_preview(spec: FoldSpec) -> str:
    """Render a transparent text preview of a FoldSpec."""
    lines = [
        f"Job: {spec.name}",
        f"Source: {spec.metadata.source}",
        f"Backend: {spec.backend}",
        f"Assembly: {spec.assembly}",
        f"Ambiguous: {str(spec.ambiguous).lower()}",
        "Chains:",
    ]
    if spec.chains:
        for chain in spec.chains:
            sequence = _chain_sequence_for_preview(spec, chain.id)
            lines.append(f"  {chain.id}: {chain.type}, {len(sequence)} aa")
            if chain.segments:
                lines.append("    segments:")
                for segment in chain.segments:
                    lines.append(f"      - {_segment_preview_label(spec, segment)}")
    else:
        for entity in spec.entities:
            entity_sequence = getattr(entity, "sequence", None)
            if isinstance(entity_sequence, str):
                lines.append(f"  {entity.id}: {entity.type}, {len(entity_sequence)} aa")

    lines.append("Layout:")
    for relationship in spec.relationships:
        if relationship.mode == "fusion":
            linker = _linker_for_preview(spec, relationship.linker_id)
            lines.append(
                "  fusion: "
                + " + ".join(relationship.chain_ids)
                + f" -> {relationship.fused_chain_id}"
                + linker
            )
        else:
            lines.append("  separate chains: " + ", ".join(relationship.chain_ids))
    if not spec.relationships:
        lines.append("  separate chains: " + ", ".join(entity.id for entity in spec.entities))

    if spec.sequence_registry:
        lines.append("Sequences:")
        for entry in spec.sequence_registry:
            marker = "verified" if entry.verified else "unverified"
            lines.append(f"  {entry.id}: {len(entry.sequence)} aa, {entry.source}, {marker}")
    if spec.metadata.warnings:
        lines.append("Warnings:")
        lines.extend(f"  {warning}" for warning in spec.metadata.warnings)
    auto_entries = [entry for entry in spec.sequence_registry if entry.source == "auto"]
    if auto_entries:
        lines.append("Auto-found candidate sequences:")
        for entry in auto_entries:
            lines.append(
                f"  {entry.id}: {len(entry.sequence)} aa, unverified, confirm before export"
            )
    return "\n".join(lines)


def _resolve_mode(
    request: str,
    mode: AssemblyMode,
) -> tuple[ResolvedAssembly, list[str], bool]:
    if mode != "auto":
        normalized_mode = "separate_chains" if mode == "separate" else mode
        return normalized_mode, [], False
    lowered = request.lower()
    if "fused" in lowered or "fusion" in lowered:
        return "fusion", [], False
    ambiguous_terms = ("connect", "attach", "combine", "join")
    if any(term in lowered for term in ambiguous_terms):
        warning = "assembly language was ambiguous; defaulted to separate chains"
        return "separate_chains", [warning], True
    return "separate_chains", [], False


def _job_name_from_request(request: str) -> str:
    words = re.findall(r"[A-Za-z0-9]+", request.lower())
    if not words:
        return "foldfoundry_job"
    return "_".join(words[:6])


def _chain_id(index: int, fallback: str) -> str:
    if 0 <= index < 26:
        return chr(ord("A") + index)
    cleaned = re.sub(r"[^A-Za-z0-9_]", "_", fallback).strip("_")
    return cleaned or f"chain_{index + 1}"


def _builder_sequence(record: FastaRecord | BuilderSequence) -> BuilderSequence:
    if isinstance(record, BuilderSequence):
        return record
    return BuilderSequence(
        id=record.id,
        description=record.description,
        sequence=record.sequence,
        source="user",
        verified=True,
        provenance={
            "input": "fasta_or_inline",
            "record_id": record.id,
            "description": record.description,
        },
    )


def _sequence_registry_entries(inputs: list[BuilderSequence]) -> list[dict[str, Any]]:
    used_ids: set[str] = set()
    entries: list[dict[str, Any]] = []
    for index, record in enumerate(inputs):
        sequence_id = _unique_sequence_id(_sequence_id(index, record.id), used_ids)
        entries.append(
            {
                "id": sequence_id,
                "sequence": record.sequence,
                "source": record.source,
                "verified": record.verified,
                "provenance": record.provenance
                or {
                    "input": "fasta_or_inline",
                    "record_id": record.id,
                    "description": record.description,
                },
            }
        )
    return entries


def _unique_sequence_id(base: str, used_ids: set[str]) -> str:
    candidate = base
    suffix = 2
    while candidate in used_ids:
        candidate = f"{base}_{suffix}"
        suffix += 1
    used_ids.add(candidate)
    return candidate


def _segment_type(record: BuilderSequence) -> str:
    if record.source == "resolved":
        return "resolved"
    if record.source == "auto":
        return "auto"
    return "user_sequence"


def _sequence_id(index: int, fallback: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_]", "_", fallback).strip("_").upper()
    if cleaned:
        return f"SEQ_{cleaned}"
    return f"SEQ_{index + 1}"


def _normalize_query(query: str) -> str:
    normalized = re.sub(r"[-_]+", " ", query)
    normalized = re.sub(r"\s+", " ", normalized).strip(" ,.;:")
    return normalized


def _strip_request_words(query: str) -> str:
    stripped = re.sub(r"\b(a|an|the)\b", " ", query, flags=re.IGNORECASE)
    return re.sub(
        r"\b(fusion|between|of|structure|model|predict|"
        r"fuse|fused|link|linked|connect|connected|attach|attached|join|joined|"
        r"combine|combined|complexed)\b",
        " ",
        stripped,
        flags=re.IGNORECASE,
    )


def _resolve_linker(linker: str | None, *, allow_defaults: bool) -> str | None:
    if linker is None:
        if allow_defaults:
            return DEFAULT_LINKER
        raise ValueError("fusion requires --linker or --allow-defaults")
    normalized = linker.strip()
    if normalized.lower() in {"", "none", "no-linker", "no_linker"}:
        return None
    expand_linker(normalized)
    return normalized


def _chain_sequence_for_preview(spec: FoldSpec, chain_id: str) -> str:
    for entity in spec.entities:
        if entity.id == chain_id and hasattr(entity, "sequence"):
            return str(entity.sequence)
    return ""


def _segment_preview_label(spec: FoldSpec, segment: Any) -> str:
    if segment.type == "linker":
        return f"linker: {segment.pattern}"
    entry = _sequence_entry_for_preview(spec, segment.ref)
    if entry is None:
        return f"{segment.type}: {segment.ref}"
    label = _sequence_entry_label(entry)
    return f"{segment.type}: {label}"


def _sequence_entry_for_preview(spec: FoldSpec, ref: str | None) -> Any | None:
    if ref is None:
        return None
    for entry in spec.sequence_registry:
        if entry.id == ref:
            return entry
    return None


def _sequence_entry_label(entry: Any) -> str:
    provenance = entry.provenance
    for key in ("display_name", "record_id", "description"):
        value = provenance.get(key)
        if isinstance(value, str) and value:
            return value
    if entry.id.startswith("SEQ_"):
        return str(entry.id[4:])
    return str(entry.id)


def _linker_for_preview(spec: FoldSpec, linker_id: str | None) -> str:
    if linker_id is None:
        return ""
    for linker in spec.linkers:
        if linker.id == linker_id:
            label = linker.syntax or linker.sequence
            return f" with linker {label} ({len(linker.sequence)} aa)"
    return f" with linker {linker_id}"
