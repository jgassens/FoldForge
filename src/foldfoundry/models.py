"""Canonical FoldFoundry models."""

import re
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

NonEmptyStr = Annotated[str, Field(min_length=1)]
Seed = Annotated[int, Field(strict=True, ge=1)]


class StrictModel(BaseModel):
    """Base model that rejects fields outside the slice-1 schema."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class RunConfig(StrictModel):
    """Execution intent for a FoldSpec."""

    mode: Literal["export_only", "dry_run"]
    model_dir: NonEmptyStr | None = None
    database_dir: NonEmptyStr | None = None
    output_dir: NonEmptyStr | None = None
    container_image: NonEmptyStr = "alphafold3"

    @model_validator(mode="after")
    def validate_dry_run_paths(self) -> "RunConfig":
        """Require local AF3 paths for dry-run command rendering."""
        if self.mode != "dry_run":
            return self

        missing = []
        if self.model_dir is None:
            missing.append("model_dir")
        if self.database_dir is None:
            missing.append("database_dir")
        if missing:
            raise ValueError(f"dry_run requires {', '.join(missing)}")
        return self


class SequenceEntity(StrictModel):
    """Shared fields for inline sequence entities."""

    id: NonEmptyStr
    sequence: NonEmptyStr


class ProteinEntity(SequenceEntity):
    """Protein entity with an inline amino-acid sequence."""

    type: Literal["protein"]


class DnaEntity(SequenceEntity):
    """DNA entity with an inline nucleotide sequence."""

    type: Literal["dna"]


class RnaEntity(SequenceEntity):
    """RNA entity with an inline nucleotide sequence."""

    type: Literal["rna"]


class LigandEntity(StrictModel):
    """Ligand entity specified by exactly one inline ligand representation."""

    id: NonEmptyStr
    type: Literal["ligand"]
    smiles: NonEmptyStr | None = None
    ccd_code: NonEmptyStr | None = None

    @model_validator(mode="after")
    def validate_ligand_representation(self) -> "LigandEntity":
        """Require exactly one supported ligand representation."""
        has_smiles = self.smiles is not None
        has_ccd_code = self.ccd_code is not None
        if has_smiles == has_ccd_code:
            raise ValueError("ligand requires exactly one of smiles or ccd_code")
        return self


Entity = Annotated[
    ProteinEntity | DnaEntity | RnaEntity | LigandEntity,
    Field(discriminator="type"),
]

SequenceSource = Literal["user", "resolved", "auto"]
Assembly = Literal["separate_chains", "fusion"]
SegmentType = Literal["user_sequence", "resolved", "auto", "linker"]
ChainLayout = Literal["single_segment", "fusion"]


class SequenceRegistryEntry(StrictModel):
    """Validated sequence with source and provenance metadata."""

    id: NonEmptyStr
    sequence: NonEmptyStr
    source: SequenceSource
    verified: bool
    provenance: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def validate_auto_sequence_status(self) -> "SequenceRegistryEntry":
        """Auto-found sequences remain unverified candidates."""
        if self.source == "auto" and self.verified:
            raise ValueError("auto-found sequences must use verified=false")
        return self


class FoldSegment(StrictModel):
    """One chain segment that refers to a sequence or linker pattern."""

    type: SegmentType
    ref: NonEmptyStr | None = None
    name: NonEmptyStr | None = None
    pattern: NonEmptyStr | None = None

    @model_validator(mode="after")
    def validate_segment_reference(self) -> "FoldSegment":
        """Require refs for sequence segments and patterns for linkers."""
        if self.type == "linker":
            if self.pattern is None:
                raise ValueError("linker segments require pattern")
            return self
        if self.ref is None:
            raise ValueError(f"{self.type} segments require ref")
        return self


class ChainMetadata(StrictModel):
    """Provenance for a chain constructed by the structure builder."""

    source: NonEmptyStr = "user"
    source_detail: NonEmptyStr | None = None
    user_provided: bool = True


class FoldChain(StrictModel):
    """Backend-agnostic chain record used by the structure-builder layer."""

    id: NonEmptyStr
    sequence: NonEmptyStr | None = None
    segments: list[FoldSegment] = Field(default_factory=list)
    type: Literal["protein"] = "protein"
    metadata: ChainMetadata = Field(default_factory=ChainMetadata)

    @model_validator(mode="after")
    def validate_chain_content(self) -> "FoldChain":
        """Require either a direct sequence or segment references."""
        if self.sequence is None and not self.segments:
            raise ValueError("chains require sequence or segments")
        return self

    @property
    def layout(self) -> ChainLayout:
        """Return the derived per-chain topology layout."""
        return _chain_layout_from_segments(self.segments)


class FoldLinker(StrictModel):
    """Expanded linker sequence used in a fusion assembly."""

    id: NonEmptyStr
    sequence: NonEmptyStr
    syntax: NonEmptyStr | None = None


class ChainRelationship(StrictModel):
    """Backend-agnostic relationship between source chains."""

    mode: Literal["separate", "fusion"]
    chain_ids: Annotated[list[NonEmptyStr], Field(min_length=1)]
    fused_chain_id: NonEmptyStr | None = None
    linker_id: NonEmptyStr | None = None

    @model_validator(mode="after")
    def validate_fusion_fields(self) -> "ChainRelationship":
        """Require the fused-chain ID when a relationship describes fusion."""
        if self.mode == "fusion" and self.fused_chain_id is None:
            raise ValueError("fusion relationships require fused_chain_id")
        return self


class FoldSpecMetadata(StrictModel):
    """Transparent builder metadata for a FoldSpec."""

    source: NonEmptyStr = "manual"
    request: NonEmptyStr | None = None
    warnings: list[str] = Field(default_factory=list)


class FoldSpec(StrictModel):
    """Canonical structure-prediction job specification."""

    version: int = 1
    name: NonEmptyStr
    backend: Literal["alphafold3"]
    assembly: Assembly = "separate_chains"
    seeds: Annotated[list[Seed], Field(min_length=1)]
    entities: Annotated[list[Entity], Field(min_length=1)]
    run: RunConfig
    sequence_registry: list[SequenceRegistryEntry] = Field(default_factory=list)
    chains: list[FoldChain] = Field(default_factory=list)
    relationships: list[ChainRelationship] = Field(default_factory=list)
    linkers: list[FoldLinker] = Field(default_factory=list)
    metadata: FoldSpecMetadata = Field(default_factory=FoldSpecMetadata)
    backend_hints: dict[str, str] = Field(default_factory=dict)
    ambiguous: bool = False
    warnings: list[str] = Field(default_factory=list)

    @model_validator(mode="before")
    @classmethod
    def normalize_segment_reference_input(cls, data: Any) -> Any:
        """Normalize richer builder specs into export-ready entity specs."""
        if not isinstance(data, dict):
            return data

        normalized = dict(data)
        normalized.setdefault("backend", "alphafold3")
        normalized.setdefault("seeds", [1])
        normalized.setdefault("run", {"mode": "export_only"})
        if normalized.get("assembly") == "separate":
            normalized["assembly"] = "separate_chains"

        chains = _normalized_chains(normalized)
        if chains:
            normalized["chains"] = chains
            normalized["sequence_registry"] = _normalized_sequence_registry(normalized, chains)

        if not normalized.get("entities") and chains:
            normalized["entities"] = _entities_from_chains(
                chains,
                normalized["sequence_registry"],
            )

        if not normalized.get("relationships") and chains:
            normalized["relationships"] = _relationships_from_chains(chains)

        metadata = normalized.get("metadata")
        if isinstance(metadata, dict):
            warnings = list(metadata.get("warnings", []))
            warnings.extend(normalized.get("warnings", []))
            if warnings:
                normalized["warnings"] = _dedupe_strings(warnings)
                metadata["warnings"] = normalized["warnings"]
                normalized["metadata"] = metadata
        return normalized

    @field_validator("seeds")
    @classmethod
    def validate_unique_seeds(cls, seeds: list[int]) -> list[int]:
        """Reject duplicate model seeds."""
        if len(seeds) != len(set(seeds)):
            raise ValueError("seeds must be unique")
        return seeds

    @field_validator("entities")
    @classmethod
    def validate_unique_entity_ids(cls, entities: list[Entity]) -> list[Entity]:
        """Reject duplicate entity IDs."""
        ids = [entity.id for entity in entities]
        if len(ids) != len(set(ids)):
            raise ValueError("entity IDs must be unique")
        return entities

    @field_validator("chains")
    @classmethod
    def validate_unique_chain_ids(cls, chains: list[FoldChain]) -> list[FoldChain]:
        """Reject duplicate builder chain IDs."""
        ids = [chain.id for chain in chains]
        if len(ids) != len(set(ids)):
            raise ValueError("chain IDs must be unique")
        return chains

    @field_validator("linkers")
    @classmethod
    def validate_unique_linker_ids(cls, linkers: list[FoldLinker]) -> list[FoldLinker]:
        """Reject duplicate linker IDs."""
        ids = [linker.id for linker in linkers]
        if len(ids) != len(set(ids)):
            raise ValueError("linker IDs must be unique")
        return linkers

    @field_validator("sequence_registry")
    @classmethod
    def validate_unique_sequence_ids(
        cls,
        sequence_registry: list[SequenceRegistryEntry],
    ) -> list[SequenceRegistryEntry]:
        """Reject duplicate sequence registry IDs."""
        ids = [entry.id for entry in sequence_registry]
        if len(ids) != len(set(ids)):
            raise ValueError("sequence IDs must be unique")
        return sequence_registry


def _normalized_chains(data: dict[str, Any]) -> list[dict[str, Any]]:
    raw_chains = data.get("chains")
    if not isinstance(raw_chains, list):
        return []
    chains: list[dict[str, Any]] = []
    for raw_chain in raw_chains:
        if not isinstance(raw_chain, dict):
            chains.append(raw_chain)
            continue
        chain = dict(raw_chain)
        sequence = chain.get("sequence")
        if isinstance(sequence, str) and not chain.get("segments"):
            sequence_id = _direct_sequence_id(chain["id"], data.get("sequence_registry"))
            chain["segments"] = [{"type": "user_sequence", "ref": sequence_id}]
        chains.append(chain)
    return chains


def _normalized_sequence_registry(
    data: dict[str, Any],
    chains: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    raw_registry = data.get("sequence_registry", [])
    registry = [dict(entry) for entry in raw_registry if isinstance(entry, dict)]
    known_ids = {entry.get("id") for entry in registry}
    for chain in chains:
        sequence = chain.get("sequence")
        if not isinstance(sequence, str):
            continue
        sequence_id = _direct_sequence_id(chain["id"], registry)
        if sequence_id in known_ids:
            continue
        registry.append(
            {
                "id": sequence_id,
                "sequence": sequence,
                "source": "user",
                "verified": True,
                "provenance": {"chain_id": chain["id"], "input": "direct_chain_sequence"},
            }
        )
        known_ids.add(sequence_id)
    return registry


def _direct_sequence_id(chain_id: Any, registry: Any) -> str:
    base = re.sub(r"[^A-Za-z0-9_]+", "_", str(chain_id)).strip("_") or "CHAIN"
    candidate = f"SEQ_{base}"
    if not isinstance(registry, list):
        return candidate
    existing = {entry.get("id") for entry in registry if isinstance(entry, dict)}
    if candidate not in existing:
        return candidate
    index = 2
    while f"{candidate}_{index}" in existing:
        index += 1
    return f"{candidate}_{index}"


def _entities_from_chains(
    chains: list[dict[str, Any]],
    registry: list[dict[str, Any]],
) -> list[dict[str, str]]:
    registry_map = {str(entry["id"]): str(entry["sequence"]) for entry in registry}
    assembled = [
        (str(chain["id"]), _assemble_chain_sequence(chain, registry_map)) for chain in chains
    ]
    return [
        {"id": chain_id, "type": "protein", "sequence": sequence}
        for chain_id, sequence in assembled
    ]


def _assemble_chain_sequence(chain: dict[str, Any], registry: dict[str, str]) -> str:
    segments = chain.get("segments")
    if not isinstance(segments, list) or not segments:
        sequence = chain.get("sequence")
        return str(sequence) if isinstance(sequence, str) else ""
    parts: list[str] = []
    for segment in segments:
        if not isinstance(segment, dict):
            continue
        if segment.get("type") == "linker":
            parts.append(_expand_linker_pattern(str(segment.get("pattern", ""))))
            continue
        ref = segment.get("ref")
        if not isinstance(ref, str) or ref not in registry:
            raise ValueError(f"segment ref {ref!r} does not exist in sequence_registry")
        parts.append(registry[ref])
    return "".join(parts)


def _relationships_from_chains(chains: list[dict[str, Any]]) -> list[dict[str, Any]]:
    relationships: list[dict[str, Any]] = []
    separate_chain_ids: list[str] = []
    for chain in chains:
        chain_id = str(chain["id"])
        if _chain_layout_from_raw_segments(chain.get("segments")) == "fusion":
            relationships.append(
                {
                    "mode": "fusion",
                    "chain_ids": [chain_id],
                    "fused_chain_id": chain_id,
                }
            )
        else:
            separate_chain_ids.append(chain_id)
    if separate_chain_ids:
        relationships.append({"mode": "separate", "chain_ids": separate_chain_ids})
    return relationships


def _chain_layout_from_segments(segments: list[FoldSegment]) -> ChainLayout:
    has_linker = any(segment.type == "linker" for segment in segments)
    sequence_segment_count = sum(1 for segment in segments if segment.type != "linker")
    if has_linker or sequence_segment_count > 1:
        return "fusion"
    return "single_segment"


def _chain_layout_from_raw_segments(segments: Any) -> ChainLayout:
    if not isinstance(segments, list):
        return "single_segment"
    has_linker = any(
        isinstance(segment, dict) and segment.get("type") == "linker" for segment in segments
    )
    sequence_segment_count = sum(
        1 for segment in segments if isinstance(segment, dict) and segment.get("type") != "linker"
    )
    if has_linker or sequence_segment_count > 1:
        return "fusion"
    return "single_segment"


def _expand_linker_pattern(pattern: str) -> str:
    normalized = pattern.strip().upper()
    match = re.fullmatch(r"(?P<motif>[A-Z]+)(?:X(?P<count>[1-9][0-9]*))?", normalized)
    if match is None:
        raise ValueError("linker must look like GGGGS or GGGGSx3")
    return match.group("motif") * int(match.group("count") or "1")


def _dedupe_strings(values: list[Any]) -> list[str]:
    deduped: list[str] = []
    for value in values:
        item = str(value)
        if item not in deduped:
            deduped.append(item)
    return deduped
