"""Opt-in live public resolver smoke tests."""

import urllib.error

import pytest

from foldfoundry.resolvers import (
    NcbiProteinResolver,
    RcsbResolver,
    ResolvedSequenceCandidate,
    SequenceResolver,
    UniProtKBResolver,
)

pytestmark = pytest.mark.live


def test_live_uniprot_resolves_her2_accession() -> None:
    candidates = _resolve_or_fail(
        UniProtKBResolver(),
        "P04626",
        source="uniprot",
    )

    candidate = candidates[0]
    _assert_candidate_shape(candidate, source="uniprot", query="P04626")
    assert candidate.accession == "P04626"
    assert candidate.reviewed is True


def test_live_ncbi_resolves_her2_refseq_accession() -> None:
    resolver = NcbiProteinResolver(tool="foldfoundry-live-test")
    if not resolver.email:
        pytest.skip("NCBI live smoke requires NCBI_EMAIL")

    candidates = _resolve_or_fail(
        resolver,
        "NP_004439.2",
        source="ncbi",
    )

    candidate = candidates[0]
    _assert_candidate_shape(candidate, source="ncbi", query="NP_004439.2")
    assert candidate.accession


def test_live_rcsb_resolves_her2_related_entity() -> None:
    candidates = _resolve_or_fail(
        RcsbResolver(),
        "HER2 extracellular domain",
        source="rcsb",
    )

    candidate = candidates[0]
    _assert_candidate_shape(candidate, source="rcsb", query="HER2 extracellular domain")
    assert candidate.accession


def _resolve_or_fail(
    resolver: SequenceResolver,
    query: str,
    *,
    source: str,
) -> list[ResolvedSequenceCandidate]:
    try:
        candidates = resolver.resolve(query, limit=3)
    except (TimeoutError, urllib.error.URLError, urllib.error.HTTPError) as exc:
        pytest.fail(f"{source} live resolver failed for {query!r}: {exc}")
    except Exception as exc:
        pytest.fail(f"{source} live resolver crashed for {query!r}: {exc}")
    assert candidates, f"{source} live resolver returned no candidates for {query!r}"
    return candidates


def _assert_candidate_shape(
    candidate: ResolvedSequenceCandidate,
    *,
    source: str,
    query: str,
) -> None:
    assert candidate.source == source
    assert candidate.id
    assert candidate.name
    assert candidate.sequence
    assert candidate.length > 0
    assert candidate.source_url.startswith("https://")
    assert candidate.provenance["resolver"] == source
    assert candidate.provenance["query"] == query
    assert candidate.retrieved_at
