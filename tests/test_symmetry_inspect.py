"""Tests for structure symmetry inspection."""

import json
from pathlib import Path

from typer.testing import CliRunner

from foldfoundry.cli import app
from foldfoundry.modules.symmetry_graft import (
    detect_structure_format,
    inspect_structure,
    load_structure,
)

FIXTURES = Path(__file__).parent / "fixtures" / "structures"


def test_detect_structure_format_accepts_pdb_and_mmcif() -> None:
    assert detect_structure_format(FIXTURES / "tiny_assembly.cif") == "mmcif"
    assert detect_structure_format(FIXTURES / "tiny_biomt.pdb") == "pdb"


def test_load_structure_indexes_source_frame_atoms() -> None:
    handle = load_structure(FIXTURES / "tiny_assembly.cif")

    assert handle.format == "mmcif"
    assert len(handle.atoms) == 4
    assert handle.atoms[0].chain_id == "A"
    assert handle.atoms[0].residue_number == 1
    assert handle.coordinate_frame.unit_cell["a"] == 20.0


def test_inspect_mmcif_reports_assembly_crystal_and_deposited_contexts() -> None:
    report = inspect_structure(FIXTURES / "tiny_assembly.cif")

    assert report.format == "mmcif"
    assert report.atom_count == 4
    assert report.chain_count == 1
    modes = [context.mode for context in report.symmetry_contexts]
    assert modes == ["biological_assembly", "crystal_packing", "deposited"]
    assembly = report.symmetry_contexts[0]
    assert assembly.assembly_id == "1"
    assert [operator.id for operator in assembly.operators] == ["1", "2"]
    assert assembly.chain_operator_mapping == {"A": ["1", "2"]}
    crystal = report.symmetry_contexts[1]
    assert crystal.space_group == "P 1"
    assert crystal.unit_cell["gamma"] == 120.0


def test_inspect_pdb_reports_biomt_mtrix_crystal_and_deposited_contexts() -> None:
    report = inspect_structure(FIXTURES / "tiny_biomt.pdb")

    modes = [context.mode for context in report.symmetry_contexts]
    assert modes == ["biological_assembly", "ncs", "crystal_packing", "deposited"]
    assembly = report.symmetry_contexts[0]
    assert assembly.chain_operator_mapping == {"A": ["biomt_1", "biomt_2"]}
    assert [operator.source for operator in assembly.operators] == ["biomt", "biomt"]
    ncs = report.symmetry_contexts[1]
    assert [operator.id for operator in ncs.operators] == ["mtrix_1"]
    crystal = report.symmetry_contexts[2]
    assert crystal.space_group == "P 1"


def test_cli_symmetry_inspect_prints_json() -> None:
    result = CliRunner().invoke(
        app,
        ["symmetry", "inspect", str(FIXTURES / "tiny_assembly.cif"), "--json"],
    )

    assert result.exit_code == 0
    payload = json.loads(result.output)
    assert payload["format"] == "mmcif"
    assert payload["symmetry_contexts"][0]["mode"] == "biological_assembly"
    assert payload["dependency_versions"]["gemmi"]


def test_cli_symmetry_inspect_writes_report(tmp_path: Path) -> None:
    output_path = tmp_path / "symmetry_report.json"

    result = CliRunner().invoke(
        app,
        [
            "symmetry",
            "inspect",
            str(FIXTURES / "tiny_biomt.pdb"),
            "--out",
            str(output_path),
        ],
    )

    assert result.exit_code == 0
    payload = json.loads(output_path.read_text(encoding="utf-8"))
    assert payload["format"] == "pdb"
    assert "OK: wrote symmetry report" in result.output
