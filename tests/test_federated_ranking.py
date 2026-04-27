"""Tests for federated sequence-search planning and ranking."""

from __future__ import annotations

import pytest

from foldfoundry.resolvers import (
    MultiSourceResolver,
    QueryPlanner,
    ResolvedSequenceCandidate,
    ResolverConfigError,
    rank_candidates,
)

SEQ_A = "MAKLETVTLGNIGKDGKQTLVLNPRGVN"
SEQ_B = "MSTNPKPQRKTKRNTNRRPQDVKFPGGGQ"
SEQ_C = "MDYKDDDDKGENLYFQGSGGGGSGGGGS"


def _candidate(
    source: str,
    accession: str,
    *,
    sequence: str = SEQ_A,
    name: str = "HER2 receptor",
    source_rank: int = 1,
    aliases: tuple[str, ...] = (),
    organism: str | None = "Homo sapiens",
    reviewed: bool | None = None,
    provenance: dict[str, object] | None = None,
) -> ResolvedSequenceCandidate:
    return ResolvedSequenceCandidate(
        id=accession,
        accession=accession,
        name=name,
        sequence=sequence,
        source=source,
        source_url=f"https://example.test/{source}/{accession}",
        source_rank=source_rank,
        aliases=aliases,
        organism=organism,
        reviewed=reviewed,
        provenance=provenance or {},
    )


def test_query_planner_routes_accessions_pdb_ids_names_and_sequences() -> None:
    planner = QueryPlanner()
    sources = ("local", "uniprot", "ncbi", "rcsb")

    assert planner.plan("P04626", requested_sources=sources).sources == (
        "uniprot",
        "local",
        "ncbi",
        "rcsb",
    )
    assert planner.plan("NP_004439.2", requested_sources=sources).sources[0] == "ncbi"
    assert planner.plan("1N8Z", requested_sources=sources).sources[0] == "rcsb"
    assert planner.plan("HER2 extracellular domain", requested_sources=sources).sources == sources
    assert planner.plan(SEQ_A, requested_sources=sources).sources == ("local",)


def test_rrf_fuses_sources_and_merges_exact_sequence_hashes() -> None:
    candidates = [
        _candidate("uniprot", "P04626", source_rank=1, aliases=("ERBB2",), reviewed=True),
        _candidate("local", "HER2_LAB", source_rank=3, aliases=("HER2",)),
        _candidate("ncbi", "NP_004439.2", source_rank=2),
        _candidate("rcsb", "1N8Z_1", source_rank=1),
    ]

    ranked = rank_candidates(candidates, query="HER2")

    assert len(ranked) == 1
    assert ranked[0].sequence_hash is not None
    assert ranked[0].rrf_score > 0
    assert ranked[0].final_score > ranked[0].rrf_score
    assert ranked[0].source_rank is None
    assert {item["source"] for item in ranked[0].evidence} == {
        "local",
        "uniprot",
        "ncbi",
        "rcsb",
    }
    assert all("source_rank" in item for item in ranked[0].evidence)
    assert all("source_candidate_id" in item for item in ranked[0].evidence)


def test_merger_combines_candidates_by_cross_reference() -> None:
    candidates = [
        _candidate("uniprot", "P04626", sequence=SEQ_A, reviewed=True),
        _candidate(
            "rcsb",
            "1N8Z_1",
            sequence=SEQ_B,
            provenance={"cross_references": ["P04626"]},
        ),
    ]

    ranked = rank_candidates(candidates, query="P04626")

    assert len(ranked) == 1
    assert {item["source"] for item in ranked[0].evidence} == {"uniprot", "rcsb"}


def test_exact_accession_match_beats_broad_text_match() -> None:
    ranked = rank_candidates(
        [
            _candidate("uniprot", "Q99999", source_rank=1, reviewed=True),
            _candidate("uniprot", "P04626", source_rank=5, reviewed=True),
        ],
        query="P04626",
    )

    assert ranked[0].accession == "P04626"
    assert "exact accession match" in ranked[0].rank_explanation


def test_local_candidate_ranks_above_public_candidate_when_otherwise_similar() -> None:
    ranked = rank_candidates(
        [
            _candidate("uniprot", "P04626", sequence=SEQ_A, source_rank=1, reviewed=True),
            _candidate("local", "HER2_LAB", sequence=SEQ_B, source_rank=2),
        ],
        query="HER2",
    )

    assert ranked[0].source == "local"
    assert "local/private evidence" in ranked[0].rank_explanation


def test_reviewed_uniprot_entry_beats_unreviewed_entry() -> None:
    ranked = rank_candidates(
        [
            _candidate("uniprot", "A0A000", sequence=SEQ_A, source_rank=1, reviewed=False),
            _candidate("uniprot", "P04626", sequence=SEQ_B, source_rank=2, reviewed=True),
        ],
        query="HER2",
    )

    assert ranked[0].accession == "P04626"
    assert "reviewed UniProt evidence" in ranked[0].rank_explanation


def test_generic_query_token_overlap_can_beat_review_status() -> None:
    ranked = rank_candidates(
        [
            _candidate(
                "uniprot",
                "Q99999",
                sequence=SEQ_A,
                name="Unrelated reference entry",
                source_rank=1,
                reviewed=True,
            ),
            _candidate(
                "rcsb",
                "1TAR_1",
                sequence=SEQ_B,
                name="Target scaffold binder",
                source_rank=1,
            ),
        ],
        query="modifier target scaffold",
    )

    assert ranked[0].accession == "1TAR_1"
    assert "query token overlap" in ranked[0].rank_explanation


def test_wrong_organism_and_fragment_penalties_affect_ranking() -> None:
    wrong_organism = _candidate(
        "uniprot",
        "MOUSE1",
        sequence=SEQ_A,
        source_rank=1,
        aliases=("HER2",),
        organism="Mus musculus",
        reviewed=True,
    )
    human = _candidate(
        "uniprot",
        "P04626",
        sequence=SEQ_B,
        source_rank=2,
        aliases=("HER2",),
        organism="Homo sapiens",
        reviewed=True,
    )
    fragment = _candidate(
        "uniprot",
        "FRAG1",
        sequence=SEQ_C,
        name="HER2 receptor fragment",
        source_rank=1,
        aliases=("HER2",),
        reviewed=True,
    )
    full = _candidate(
        "uniprot",
        "FULL1",
        sequence=SEQ_B,
        name="HER2 receptor",
        source_rank=2,
        aliases=("HER2",),
        reviewed=True,
    )

    organism_ranked = rank_candidates([wrong_organism, human], query="human HER2")
    fragment_ranked = rank_candidates([fragment, full], query="HER2")

    assert organism_ranked[0].accession == "P04626"
    assert "wrong organism penalty" in organism_ranked[1].rank_explanation
    assert fragment_ranked[0].accession == "FULL1"
    assert "fragment penalty" in fragment_ranked[1].rank_explanation


def test_wrong_organism_penalty_requires_explicit_organism_intent() -> None:
    mouse = _candidate(
        "uniprot",
        "MOUSE1",
        sequence=SEQ_A,
        source_rank=1,
        aliases=("HER2",),
        organism="Mus musculus",
        reviewed=True,
    )
    human = _candidate(
        "uniprot",
        "P04626",
        sequence=SEQ_B,
        source_rank=2,
        aliases=("HER2",),
        organism="Homo sapiens",
        reviewed=True,
    )

    ranked = rank_candidates([mouse, human], query="HER2")

    assert all("wrong organism penalty" not in item.rank_explanation for item in ranked)


def test_multi_source_resolver_warns_on_timeout_when_other_sources_succeed() -> None:
    class EmptyResolver:
        source_name = "local"

        def resolve(self, query: str, *, limit: int = 5) -> list[ResolvedSequenceCandidate]:
            return []

    class TimeoutResolver:
        source_name = "rcsb"

        def resolve(self, query: str, *, limit: int = 5) -> list[ResolvedSequenceCandidate]:
            raise TimeoutError("slow source")

    result = MultiSourceResolver(
        {"local": EmptyResolver(), "rcsb": TimeoutResolver()},
    ).resolve("HER2", sources=("local", "rcsb"))

    assert result.candidates == []
    assert result.warnings == ["rcsb: timed out: slow source"]


def test_multi_source_resolver_raises_when_only_selected_source_fails() -> None:
    class FailingResolver:
        source_name = "ncbi"

        def resolve(self, query: str, *, limit: int = 5) -> list[ResolvedSequenceCandidate]:
            raise ResolverConfigError("NCBI resolver requires NCBI_EMAIL")

    resolver = MultiSourceResolver(
        {"ncbi": FailingResolver()},
        ignore_config_errors=False,
    )

    with pytest.raises(ResolverConfigError, match="NCBI_EMAIL"):
        resolver.resolve("HER2", sources=("ncbi",))
