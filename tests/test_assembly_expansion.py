"""Tests for biological assembly expansion."""

import json
from pathlib import Path

import numpy as np
from typer.testing import CliRunner

from foldfoundry.cli import app
from foldfoundry.modules.symmetry_graft import (
    expand_biological_assembly,
    inspect_structure,
    load_structure,
    write_atom_records_mmcif,
)
from foldfoundry.modules.symmetry_graft.assembly import select_biological_assembly_context

FIXTURES = Path(__file__).parent / "fixtures" / "structures"


def test_expand_biological_assembly_applies_mmcif_operators() -> None:
    handle = load_structure(FIXTURES / "tiny_assembly.cif")
    report = inspect_structure(FIXTURES / "tiny_assembly.cif")
    context = select_biological_assembly_context(report.symmetry_contexts)

    atoms, result = expand_biological_assembly(handle, context)

    assert result.assembly_id == "1"
    assert result.atom_count == 8
    assert result.chain_count == 2
    assert result.operator_count == 2
    assert result.chain_copy_mapping == {"A:1": "A", "A:2": "A_2"}
    assert len(atoms) == 8
    assert atoms[1].chain_id == "A"
    assert atoms[5].chain_id == "A_2"
    assert atoms[1].x == 1.45
    assert atoms[5].x == -1.45
    assert atoms[6].y == -1.25


def test_expand_biological_assembly_handles_composite_operator_expressions() -> None:
    handle = load_structure(FIXTURES / "tiny_composite_assembly.cif")
    report = inspect_structure(FIXTURES / "tiny_composite_assembly.cif")
    context = select_biological_assembly_context(report.symmetry_contexts)

    atoms, result = expand_biological_assembly(handle, context)

    assert [operator.id for operator in context.operators] == ["X0x1", "X0x2"]
    assert result.chain_copy_mapping == {"A:X0x1": "A_X0x1", "A:X0x2": "A_X0x2"}
    assert [(atom.chain_id, atom.x, atom.y, atom.z) for atom in atoms] == [
        ("A_X0x1", 11.0, 2.0, 3.0),
        ("A_X0x1", 12.0, 2.0, 3.0),
        ("A_X0x2", 11.0, 7.0, 3.0),
        ("A_X0x2", 12.0, 7.0, 3.0),
    ]


def test_write_expanded_assembly_as_mmcif_round_trips(tmp_path: Path) -> None:
    handle = load_structure(FIXTURES / "tiny_assembly.cif")
    report = inspect_structure(FIXTURES / "tiny_assembly.cif")
    context = select_biological_assembly_context(report.symmetry_contexts)
    atoms, _result = expand_biological_assembly(handle, context)
    output_path = tmp_path / "expanded.cif"

    write_atom_records_mmcif(
        atoms,
        output_path,
        coordinate_frame=handle.coordinate_frame,
        force=True,
    )

    reloaded = load_structure(output_path)
    assert len(reloaded.atoms) == 8
    assert {atom.chain_id for atom in reloaded.atoms} == {"A", "A_2"}
    assert reloaded.coordinate_frame.unit_cell["a"] == 20.0
    assert reloaded.coordinate_frame.space_group == "P 1"


def test_biotite_get_assembly_matches_fixture_atom_count_and_coordinates() -> None:
    import biotite.structure.io.pdbx as pdbx

    fixture = FIXTURES / "tiny_assembly.cif"
    handle = load_structure(fixture)
    report = inspect_structure(fixture)
    context = select_biological_assembly_context(report.symmetry_contexts)
    atoms, _result = expand_biological_assembly(handle, context)

    cif_file = pdbx.CIFFile.read(str(fixture))
    biotite_assembly = pdbx.get_assembly(cif_file, "1")
    biotite_coordinates = np.asarray(biotite_assembly.coord, dtype=np.float64).reshape(-1, 3)
    foldforge_coordinates = np.asarray(
        [(atom.x, atom.y, atom.z) for atom in atoms],
        dtype=np.float64,
    )

    assert biotite_assembly.array_length() == len(atoms)
    assert np.allclose(biotite_coordinates, foldforge_coordinates)


def test_cli_symmetry_expand_writes_mmcif_and_report(tmp_path: Path) -> None:
    output_path = tmp_path / "engineered_assembly.cif"
    report_path = tmp_path / "assembly_report.json"

    result = CliRunner().invoke(
        app,
        [
            "symmetry",
            "expand",
            str(FIXTURES / "tiny_assembly.cif"),
            "--assembly-id",
            "1",
            "--out",
            str(output_path),
            "--report-out",
            str(report_path),
        ],
    )

    assert result.exit_code == 0
    assert output_path.exists()
    assert "OK: wrote biological assembly" in result.output
    payload = json.loads(report_path.read_text(encoding="utf-8"))
    assert payload["assembly_id"] == "1"
    assert payload["atom_count"] == 8
    assert payload["chain_copy_mapping"] == {"A:1": "A", "A:2": "A_2"}
