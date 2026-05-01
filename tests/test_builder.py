"""Tests for the structure-builder layer."""

import pytest

from foldfoundry.builder import (
    BuilderSequence,
    build_fold_spec,
    expand_linker,
    infer_sequence_queries,
)
from foldfoundry.io.fasta import FastaRecord


def test_expand_linker_repeats_motif() -> None:
    assert expand_linker("GGGGSx3") == "GGGGSGGGGSGGGGS"


def test_expand_linker_rejects_invalid_syntax() -> None:
    with pytest.raises(ValueError, match="linker must look"):
        expand_linker("GGGGSx0")


def test_build_defaults_unclear_request_to_separate_chains() -> None:
    result = build_fold_spec(
        "connect these proteins",
        [
            FastaRecord(id="one", description="one", sequence="MKT"),
            FastaRecord(id="two", description="two", sequence="ACD"),
        ],
    )

    assert [entity.id for entity in result.spec.entities] == ["A", "B"]
    assert result.spec.relationships[0].mode == "separate"
    assert result.spec.ambiguous
    assert result.warnings == ("assembly language was ambiguous; defaulted to separate chains",)


def test_build_fusion_assembles_one_chain_with_linker_metadata() -> None:
    result = build_fold_spec(
        "first fused to second",
        [
            FastaRecord(id="first", description="first", sequence="MKT"),
            FastaRecord(id="second", description="second", sequence="ACD"),
        ],
        linker="GGGGSx2",
    )

    assert len(result.spec.entities) == 1
    assert result.spec.entities[0].sequence == "MKTGGGGSGGGGSACD"
    assert result.spec.relationships[0].mode == "fusion"
    assert result.spec.linkers[0].sequence == "GGGGSGGGGS"
    assert result.spec.sequence_registry[0].id == "SEQ_FIRST"


def test_build_fusion_requires_linker_or_defaults() -> None:
    with pytest.raises(ValueError, match="--linker or --allow-defaults"):
        build_fold_spec(
            "first fused to second",
            [
                FastaRecord(id="first", description="first", sequence="MKT"),
                FastaRecord(id="second", description="second", sequence="ACD"),
            ],
        )


def test_build_fusion_allow_defaults_uses_default_linker() -> None:
    result = build_fold_spec(
        "first fused to second",
        [
            FastaRecord(id="first", description="first", sequence="MKT"),
            FastaRecord(id="second", description="second", sequence="ACD"),
        ],
        allow_defaults=True,
    )

    assert result.spec.entities[0].sequence == "MKTGGGGSGGGGSGGGGSACD"


def test_duplicate_sequences_are_allowed_when_ids_are_distinct() -> None:
    result = build_fold_spec(
        "separate chains",
        [
            FastaRecord(id="copy_one", description="copy one", sequence="MKT"),
            FastaRecord(id="copy_two", description="copy two", sequence="MKT"),
        ],
    )

    assert [entity.sequence for entity in result.spec.entities] == ["MKT", "MKT"]


def test_builder_uniquifies_duplicate_resolved_sequence_ids() -> None:
    result = build_fold_spec(
        "same accession twice",
        [
            BuilderSequence(
                id="P04626",
                description="HER2 first",
                sequence="MKT",
                source="resolved",
                verified=True,
            ),
            BuilderSequence(
                id="P04626",
                description="HER2 second",
                sequence="MKT",
                source="resolved",
                verified=True,
            ),
        ],
    )

    assert [entry.id for entry in result.spec.sequence_registry] == [
        "SEQ_P04626",
        "SEQ_P04626_2",
    ]


def test_resolved_sequences_keep_resolved_provenance() -> None:
    result = build_fold_spec(
        "qbeta coat protein fused to her2 nanobody",
        [
            BuilderSequence(
                id="1QBE_1",
                description="Qbeta coat protein",
                sequence="MKT",
                source="resolved",
                verified=True,
                provenance={"resolver": "rcsb", "query": "qbeta coat protein"},
            ),
            BuilderSequence(
                id="7HER_1",
                description="HER2 nanobody",
                sequence="ACD",
                source="resolved",
                verified=True,
                provenance={"resolver": "rcsb", "query": "her2 nanobody"},
            ),
        ],
        linker="GGGGSx1",
    )

    assert [entry.source for entry in result.spec.sequence_registry] == ["resolved", "resolved"]
    assert result.spec.chains[0].segments[0].type == "resolved"
    assert result.spec.entities[0].sequence == "MKTGGGGSACD"


def test_infer_sequence_queries_from_fusion_request() -> None:
    assert infer_sequence_queries("a fusion between qbeta coat protein and a her-2 nanobody") == [
        "qbeta coat protein",
        "her 2 nanobody",
    ]


def test_infer_sequence_queries_tolerates_partial_request_wording() -> None:
    assert infer_sequence_queries("a fusion between qbeta coat protein and a her-2 nanobo") == [
        "qbeta coat protein",
        "her 2 nanobo",
    ]


def test_infer_sequence_queries_strips_fused_to_connector() -> None:
    assert infer_sequence_queries("qbeta coat protein fused to an anti-her2 antibody") == [
        "qbeta coat protein",
        "anti her2 antibody",
    ]


def test_infer_sequence_queries_strips_fusion_to_connector() -> None:
    assert infer_sequence_queries("esat-6 fusion to qbeta coat protein") == [
        "esat 6",
        "qbeta coat protein",
    ]
