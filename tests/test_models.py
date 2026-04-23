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
