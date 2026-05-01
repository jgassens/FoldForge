"""Federated sequence resolver."""

from dataclasses import dataclass, field, replace

from foldfoundry.resolvers.base import (
    ResolvedSequenceCandidate,
    ResolverConfigError,
    SequenceResolver,
)
from foldfoundry.resolvers.local import LocalSequenceRegistryResolver
from foldfoundry.resolvers.ncbi import NcbiProteinResolver
from foldfoundry.resolvers.ranking import QueryPlanner, rank_candidates
from foldfoundry.resolvers.rcsb import RcsbResolver
from foldfoundry.resolvers.uniprot import UniProtKBResolver

DEFAULT_SOURCE_ORDER = ("local", "uniprot", "ncbi", "rcsb")
PUBLIC_SOURCES = frozenset({"uniprot", "ncbi", "rcsb"})


@dataclass(frozen=True, slots=True)
class MultiSourceResult:
    """Candidate results plus non-fatal source warnings."""

    candidates: list[ResolvedSequenceCandidate]
    warnings: list[str] = field(default_factory=list)
    query_type: str = "name"


class MultiSourceResolver:
    """Resolve sequence candidates across multiple source resolvers."""

    def __init__(
        self,
        resolvers: dict[str, SequenceResolver] | None = None,
        *,
        ignore_config_errors: bool = True,
    ) -> None:
        self.resolvers = resolvers or default_resolvers()
        self.ignore_config_errors = ignore_config_errors
        self.planner = QueryPlanner()

    def resolve(
        self,
        query: str,
        *,
        sources: tuple[str, ...] = DEFAULT_SOURCE_ORDER,
        limit_per_source: int = 5,
    ) -> MultiSourceResult:
        """Return ranked, source-labeled candidates from enabled resolvers."""
        plan = self.planner.plan(query, requested_sources=sources)
        candidates: list[ResolvedSequenceCandidate] = []
        warnings: list[str] = []
        for source in plan.sources:
            resolver = self.resolvers.get(source)
            if resolver is None:
                warnings.append(f"{source}: unsupported sequence source")
                continue
            try:
                source_candidates = resolver.resolve(query, limit=limit_per_source)
            except ResolverConfigError as exc:
                if not self.ignore_config_errors:
                    raise
                warnings.append(f"{source}: {exc}")
                continue
            except TimeoutError as exc:
                if len(plan.sources) == 1:
                    raise
                warnings.append(f"{source}: timed out: {exc}")
                continue
            except Exception as exc:
                if len(plan.sources) == 1:
                    raise
                warnings.append(f"{source}: lookup failed: {exc}")
                continue
            candidates.extend(_with_source_ranks(source_candidates, source=source, query=query))
        ranked = rank_candidates(candidates, query=query, query_type=plan.query_type)
        return MultiSourceResult(candidates=ranked, warnings=warnings, query_type=plan.query_type)


def default_resolvers() -> dict[str, SequenceResolver]:
    """Return the default source resolver set."""
    return {
        "local": LocalSequenceRegistryResolver(),
        "uniprot": UniProtKBResolver(),
        "ncbi": NcbiProteinResolver(),
        "rcsb": RcsbResolver(),
    }


def parse_source_list(
    sources: str | None,
    *,
    local_only: bool = False,
    no_public_search: bool = False,
) -> tuple[str, ...]:
    """Parse CLI source options into a source tuple."""
    if local_only or no_public_search:
        return ("local",)
    if sources is None or not sources.strip():
        return DEFAULT_SOURCE_ORDER
    parsed = tuple(source.strip().lower() for source in sources.split(",") if source.strip())
    return parsed or DEFAULT_SOURCE_ORDER


def _with_source_ranks(
    candidates: list[ResolvedSequenceCandidate],
    *,
    source: str,
    query: str,
) -> list[ResolvedSequenceCandidate]:
    ranked = []
    for index, candidate in enumerate(candidates, start=1):
        ranked.append(
            replace(
                candidate,
                source=candidate.source or source,
                source_rank=candidate.source_rank or index,
                query=candidate.query or query,
            )
        )
    return ranked
