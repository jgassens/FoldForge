"""Tests for AlphaFold 3 JSON export."""

import json
from pathlib import Path

from foldfoundry.backends.alphafold3 import to_af3_json
from foldfoundry.io.yaml_io import load_fold_spec
from foldfoundry.models import FoldSpec

FIXTURES = Path(__file__).parent / "fixtures"
SNAPSHOTS = Path(__file__).parent / "snapshots"


def test_golden_json_matches_snapshot() -> None:
    spec = load_fold_spec(FIXTURES / "simple_protein.yaml")
    rendered = json.dumps(to_af3_json(spec), indent=2) + "\n"

    assert rendered == (SNAPSHOTS / "simple_protein_af3.json").read_text(encoding="utf-8")


def test_entity_order_preserves_yaml_order() -> None:
    spec = load_fold_spec(FIXTURES / "mixed_order.yaml")
    payload = to_af3_json(spec)

    assert [next(iter(entity)) for entity in payload["sequences"]] == [
        "dna",
        "protein",
        "ligand",
        "rna",
    ]


def test_ccd_ligand_exports_af3_native_list() -> None:
    spec = load_fold_spec(FIXTURES / "mixed_order.yaml")
    payload = to_af3_json(spec)

    assert payload["sequences"][2] == {"ligand": {"id": "L", "ccdCodes": ["ATP"]}}


def test_smiles_backslashes_are_json_escaped() -> None:
    smiles = r"CCC[C@@H](O)CC\C=C\CO"
    spec = FoldSpec.model_validate(
        {
            "name": "smiles_backslash",
            "backend": "alphafold3",
            "seeds": [1],
            "entities": [{"id": "L", "type": "ligand", "smiles": smiles}],
            "run": {"mode": "export_only"},
        }
    )

    rendered = json.dumps(to_af3_json(spec), indent=2)
    loaded = json.loads(rendered)

    assert loaded["sequences"][0]["ligand"]["smiles"] == smiles
    assert r"\\C=C\\CO" in rendered
