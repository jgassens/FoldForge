"""Shared sequence resolver models and helpers."""

from dataclasses import dataclass, field
from typing import Any, Protocol


@dataclass(frozen=True, slots=True)
class ResolvedSequenceCandidate:
    """One candidate sequence returned by a resolver."""

    id: str
    name: str
    sequence: str
    source: str
    source_url: str
    score: float | None = None
    accession: str | None = None
    candidate_id: str | None = None
    source_rank: int | None = None
    aliases: tuple[str, ...] = ()
    organism: str | None = None
    tax_id: str | None = None
    reviewed: bool | None = None
    sequence_hash: str | None = None
    query: str | None = None
    match_features: dict[str, bool] = field(default_factory=dict)
    evidence: tuple[dict[str, Any], ...] = ()
    rrf_score: float = 0.0
    final_score: float = 0.0
    rank_explanation: tuple[str, ...] = ()
    confidence: dict[str, Any] = field(default_factory=dict)
    provenance: dict[str, Any] = field(default_factory=dict)
    retrieved_at: str | None = None

    @property
    def length(self) -> int:
        """Return the amino-acid sequence length."""
        return len(self.sequence)


class SequenceResolver(Protocol):
    """Resolver interface for turning names into sequence candidates."""

    source_name: str

    def resolve(self, query: str, *, limit: int = 5) -> list[ResolvedSequenceCandidate]:
        """Return candidate protein sequences for a query."""
        ...


class ResolverConfigError(RuntimeError):
    """Raised when a resolver lacks required local configuration."""


def utc_timestamp() -> str:
    """Return a compact UTC timestamp for resolver provenance."""
    from datetime import UTC, datetime

    return datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")
