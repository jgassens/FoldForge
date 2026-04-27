"""Tests for canonical FoldSpec validation."""

import pytest
from pydantic import ValidationError

from foldfoundry.models import FoldSpec


def _valid_spec() -> dict[str, object]:
    return {
        "name": "simple_protein",
        "backend": "alphafold3",
        "seeds": [1],
        "entities": [{"id": "A", "type": "protein", "sequence": "MKT"}],
        "run": {"mode": "export_only"},
    }


def test_valid_spec_accepts_inline_protein() -> None:
    spec = FoldSpec.model_validate(_valid_spec())

    assert spec.name == "simple_protein"
    assert spec.backend == "alphafold3"


def test_missing_entities_fail() -> None:
    data = _valid_spec()
    data["entities"] = []

    with pytest.raises(ValidationError, match="List should have at least 1 item"):
        FoldSpec.model_validate(data)


def test_duplicate_entity_ids_fail() -> None:
    data = _valid_spec()
    data["entities"] = [
        {"id": "A", "type": "protein", "sequence": "MKT"},
        {"id": "A", "type": "dna", "sequence": "ATGC"},
    ]

    with pytest.raises(ValidationError, match="entity IDs must be unique"):
        FoldSpec.model_validate(data)


@pytest.mark.parametrize("seeds", [[], [0], [1.0], [1, 1]])
def test_invalid_seeds_fail(seeds: list[object]) -> None:
    data = _valid_spec()
    data["seeds"] = seeds

    with pytest.raises(ValidationError):
        FoldSpec.model_validate(data)


def test_unsupported_backend_fails() -> None:
    data = _valid_spec()
    data["backend"] = "colabfold"

    with pytest.raises(ValidationError, match="alphafold3"):
        FoldSpec.model_validate(data)


def test_file_based_sequence_fields_are_rejected() -> None:
    data = _valid_spec()
    data["entities"] = [{"id": "A", "type": "protein", "fasta": "inputs/protein.fa"}]

    with pytest.raises(ValidationError, match="fasta"):
        FoldSpec.model_validate(data)


def test_ligand_requires_exactly_one_representation() -> None:
    data = _valid_spec()
    data["entities"] = [{"id": "L", "type": "ligand", "smiles": "CCO", "ccd_code": "ATP"}]

    with pytest.raises(ValidationError, match="exactly one"):
        FoldSpec.model_validate(data)


def test_ligand_requires_a_representation() -> None:
    data = _valid_spec()
    data["entities"] = [{"id": "L", "type": "ligand"}]

    with pytest.raises(ValidationError, match="exactly one"):
        FoldSpec.model_validate(data)


def test_dry_run_accepts_required_local_paths() -> None:
    data = _valid_spec()
    data["run"] = {
        "mode": "dry_run",
        "model_dir": "/models/af3",
        "database_dir": "/databases/af3",
    }

    spec = FoldSpec.model_validate(data)

    assert spec.run.mode == "dry_run"
    assert spec.run.model_dir == "/models/af3"


def test_segment_reference_spec_normalizes_to_entities() -> None:
    spec = FoldSpec.model_validate(
        {
            "version": 1,
            "name": "segment_job",
            "assembly": "fusion",
            "sequence_registry": [
                {
                    "id": "SEQ_1",
                    "sequence": "MKT",
                    "source": "user",
                    "verified": True,
                },
                {
                    "id": "SEQ_2",
                    "sequence": "ACD",
                    "source": "user",
                    "verified": True,
                },
            ],
            "chains": [
                {
                    "id": "A",
                    "segments": [
                        {"type": "user_sequence", "ref": "SEQ_1"},
                        {"type": "linker", "pattern": "GGGGSx2"},
                        {"type": "user_sequence", "ref": "SEQ_2"},
                    ],
                }
            ],
        }
    )

    assert spec.entities[0].sequence == "MKTGGGGSGGGGSACD"
    assert spec.assembly == "fusion"
    assert spec.chains[0].layout == "fusion"


def test_mixed_segment_reference_spec_normalizes_each_chain_independently() -> None:
    spec = FoldSpec.model_validate(
        {
            "version": 1,
            "name": "mixed_segment_job",
            "assembly": "fusion",
            "sequence_registry": [
                {"id": "SEQ_X", "sequence": "AAA", "source": "user", "verified": True},
                {"id": "SEQ_Y", "sequence": "CCC", "source": "user", "verified": True},
                {"id": "SEQ_M", "sequence": "DDD", "source": "user", "verified": True},
                {"id": "SEQ_N", "sequence": "EEE", "source": "user", "verified": True},
                {"id": "SEQ_CARGO", "sequence": "FFF", "source": "user", "verified": True},
            ],
            "chains": [
                {
                    "id": "A",
                    "segments": [
                        {"type": "user_sequence", "ref": "SEQ_X"},
                        {"type": "linker", "pattern": "GGGGSx1"},
                        {"type": "user_sequence", "ref": "SEQ_Y"},
                    ],
                },
                {
                    "id": "B",
                    "segments": [
                        {"type": "user_sequence", "ref": "SEQ_M"},
                        {"type": "linker", "pattern": "GGGGSx2"},
                        {"type": "user_sequence", "ref": "SEQ_N"},
                    ],
                },
                {"id": "C", "segments": [{"type": "user_sequence", "ref": "SEQ_CARGO"}]},
            ],
        }
    )

    assert [entity.id for entity in spec.entities] == ["A", "B", "C"]
    assert [entity.sequence for entity in spec.entities] == [
        "AAAGGGGSCCC",
        "DDDGGGGSGGGGSEEE",
        "FFF",
    ]
    assert [chain.layout for chain in spec.chains] == [
        "fusion",
        "fusion",
        "single_segment",
    ]
    assert [relationship.mode for relationship in spec.relationships] == [
        "fusion",
        "fusion",
        "separate",
    ]


def test_direct_chain_sequence_normalizes_to_sequence_registry() -> None:
    spec = FoldSpec.model_validate(
        {
            "name": "direct_chain",
            "backend": "alphafold3",
            "seeds": [1],
            "run": {"mode": "export_only"},
            "chains": [{"id": "A", "sequence": "MKT"}],
        }
    )

    assert spec.sequence_registry[0].id == "SEQ_A"
    assert spec.chains[0].segments[0].ref == "SEQ_A"
    assert spec.entities[0].sequence == "MKT"


def test_duplicate_sequence_ids_fail_but_duplicate_sequences_can_pass() -> None:
    duplicate_id_data = {
        "name": "bad_registry",
        "sequence_registry": [
            {"id": "SEQ_1", "sequence": "MKT", "source": "user", "verified": True},
            {"id": "SEQ_1", "sequence": "ACD", "source": "user", "verified": True},
        ],
        "chains": [{"id": "A", "segments": [{"type": "user_sequence", "ref": "SEQ_1"}]}],
    }

    with pytest.raises(ValidationError, match="sequence IDs must be unique"):
        FoldSpec.model_validate(duplicate_id_data)

    duplicate_sequence_data = {
        "name": "duplicate_sequences",
        "sequence_registry": [
            {"id": "SEQ_1", "sequence": "MKT", "source": "user", "verified": True},
            {"id": "SEQ_2", "sequence": "MKT", "source": "user", "verified": True},
        ],
        "chains": [
            {"id": "A", "segments": [{"type": "user_sequence", "ref": "SEQ_1"}]},
            {"id": "B", "segments": [{"type": "user_sequence", "ref": "SEQ_2"}]},
        ],
    }

    spec = FoldSpec.model_validate(duplicate_sequence_data)

    assert [entity.sequence for entity in spec.entities] == ["MKT", "MKT"]


def test_auto_sequence_must_be_unverified() -> None:
    with pytest.raises(ValidationError, match="verified=false"):
        FoldSpec.model_validate(
            {
                "name": "bad_auto",
                "sequence_registry": [
                    {"id": "SEQ_AUTO", "sequence": "MKT", "source": "auto", "verified": True}
                ],
                "chains": [
                    {"id": "A", "segments": [{"type": "auto", "ref": "SEQ_AUTO"}]},
                ],
            }
        )
