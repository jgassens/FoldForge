"""Sequence resolver interfaces."""

from foldfoundry.resolvers.base import (
    ResolvedSequenceCandidate,
    ResolverConfigError,
    SequenceResolver,
)
from foldfoundry.resolvers.local import (
    LocalSequenceRecord,
    LocalSequenceRegistry,
    LocalSequenceRegistryResolver,
    default_registry_path,
)
from foldfoundry.resolvers.mock import mock_resolvers
from foldfoundry.resolvers.multi import MultiSourceResolver, MultiSourceResult
from foldfoundry.resolvers.ncbi import NcbiProteinResolver
from foldfoundry.resolvers.ranking import (
    BiologyReranker,
    CandidateMerger,
    CandidateNormalizer,
    QueryPlanner,
    RRFRanker,
    rank_candidates,
)
from foldfoundry.resolvers.rcsb import RcsbResolver
from foldfoundry.resolvers.uniprot import UniProtKBResolver

__all__ = [
    "LocalSequenceRecord",
    "LocalSequenceRegistry",
    "LocalSequenceRegistryResolver",
    "MultiSourceResolver",
    "MultiSourceResult",
    "NcbiProteinResolver",
    "BiologyReranker",
    "CandidateMerger",
    "CandidateNormalizer",
    "QueryPlanner",
    "RRFRanker",
    "RcsbResolver",
    "ResolvedSequenceCandidate",
    "ResolverConfigError",
    "SequenceResolver",
    "UniProtKBResolver",
    "default_registry_path",
    "mock_resolvers",
    "rank_candidates",
]
