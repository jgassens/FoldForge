"""Tests for AlphaFold Server manual-submission JSON export."""

import json
from pathlib import Path

import pytest

from foldfoundry.backends.alphafold_server import (
    to_alphafold_server_json,
    write_alphafold_server_json,
)
from foldfoundry.errors import ExportError
from foldfoundry.io.yaml_io import load_fold_spec
from foldfoundry.models import FoldSpec

FIXTURES = Path(__file__).parent / "fixtures"
SNAPSHOTS = Path(__file__).parent / "snapshots"


def test_golden_server_json_matches_snapshot() -> None:
    spec = load_fold_spec(FIXTURES / "simple_protein.yaml")
    rendered = json.dumps(to_alphafold_server_json(spec), indent=2) + "\n"

    assert rendered == (SNAPSHOTS / "simple_protein_alphafold_server.json").read_text(
        encoding="utf-8"
    )


def test_server_json_emits_numeric_model_seeds() -> None:
    spec = load_fold_spec(FIXTURES / "simple_protein.yaml")

    payload = to_alphafold_server_json(spec)

    assert payload[0]["modelSeeds"] == [1]
    assert isinstance(payload[0]["modelSeeds"][0], int)


def test_server_json_maps_supported_entity_types() -> None:
    spec = load_fold_spec(FIXTURES / "mixed_order.yaml")

    payload = to_alphafold_server_json(spec)

    assert payload[0]["sequences"] == [
        {"dnaSequence": {"sequence": "ATGC", "count": 1}},
        {"proteinChain": {"sequence": "MKT", "count": 1}},
        {"ligand": {"ligand": "CCD_ATP", "count": 1}},
        {"rnaSequence": {"sequence": "AGCU", "count": 1}},
    ]


def test_server_json_preserves_existing_ccd_prefix() -> None:
    spec = FoldSpec.model_validate(
        {
            "name": "ccd_prefix",
            "backend": "alphafold3",
            "seeds": [7],
            "entities": [{"id": "L", "type": "ligand", "ccd_code": "CCD_HEM"}],
            "run": {"mode": "export_only"},
        }
    )

    assert to_alphafold_server_json(spec)[0]["sequences"] == [
        {"ligand": {"ligand": "CCD_HEM", "count": 1}}
    ]


def test_server_json_rejects_smiles_ligands() -> None:
    spec = FoldSpec.model_validate(
        {
            "name": "smiles_server",
            "backend": "alphafold3",
            "seeds": [1],
            "entities": [{"id": "L", "type": "ligand", "smiles": "CCO"}],
            "run": {"mode": "export_only"},
        }
    )

    with pytest.raises(ExportError, match="does not support SMILES"):
        to_alphafold_server_json(spec)


def test_write_server_json_respects_force(tmp_path: Path) -> None:
    spec = load_fold_spec(FIXTURES / "simple_protein.yaml")
    out = tmp_path / "server.json"
    out.write_text("{}", encoding="utf-8")

    with pytest.raises(ExportError, match="file exists"):
        write_alphafold_server_json(spec, out)

    write_alphafold_server_json(spec, out, force=True)

    assert json.loads(out.read_text(encoding="utf-8"))[0]["dialect"] == "alphafoldserver"


def test_server_json_rejects_unverified_auto_sequences_by_default() -> None:
    spec = FoldSpec.model_validate(
        {
            "name": "auto_candidate",
            "sequence_registry": [
                {"id": "SEQ_AUTO", "sequence": "MKT", "source": "auto", "verified": False}
            ],
            "chains": [{"id": "A", "segments": [{"type": "auto", "ref": "SEQ_AUTO"}]}],
        }
    )

    with pytest.raises(ExportError, match="unverified auto-found"):
        to_alphafold_server_json(spec)

    assert to_alphafold_server_json(spec, allow_auto_sequence=True)[0]["sequences"] == [
        {"proteinChain": {"sequence": "MKT", "count": 1}}
    ]


def test_server_json_exports_multiple_fusion_chains_without_flattening() -> None:
    spec = FoldSpec.model_validate(
        {
            "name": "multiple_fusions",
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

    payload = to_alphafold_server_json(spec)[0]

    assert payload["sequences"] == [
        {"proteinChain": {"sequence": "AAAGGGGSCCC", "count": 1}},
        {"proteinChain": {"sequence": "DDDGGGGSGGGGSEEE", "count": 1}},
        {"proteinChain": {"sequence": "FFF", "count": 1}},
    ]
