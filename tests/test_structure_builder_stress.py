"""Stress tests for builder, resolver broker, and benchmark workflows."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from foldfoundry.cli import app
from foldfoundry.resolvers.mock import HER2_ECD_TOY

FIXTURES = Path(__file__).parent / "fixtures"
AFFIBODY_FASTA = FIXTURES / "affibody_toy.fasta"
CARGO_FASTA = FIXTURES / "cargo_toy.fasta"
AFFIBODY_SEQUENCE = "VDNKFNKELRQAFYELHLPNLNEEQRNAFIQSLKDDPSQSANLLAEAKKLNDAQAPK"
CARGO_SEQUENCE = "ACDEFGHIKLMNPQRSTVWYACDEFGHIKLMNPQRSTVWY"


def test_stress_single_user_sequence_build_and_preview(tmp_path: Path) -> None:
    runner = CliRunner()
    foldspec = tmp_path / "test_01.foldspec.json"

    result = runner.invoke(
        app,
        [
            "build",
            "Build a folding job for this affibody sequence.",
            "--fasta",
            f"AFFIBODY={AFFIBODY_FASTA}",
            "--out",
            str(foldspec),
        ],
    )

    assert result.exit_code == 0
    payload = _read_json(foldspec)
    assert payload["assembly"] == "separate_chains"
    assert len(payload["chains"]) == 1
    assert payload["sequence_registry"][0]["source"] == "user"
    assert payload["sequence_registry"][0]["verified"] is True
    assert payload["sequence_registry"][0]["sequence"] == AFFIBODY_SEQUENCE
    assert payload["ambiguous"] is False
    assert payload["warnings"] == []

    preview = runner.invoke(app, ["preview", str(foldspec)])

    assert preview.exit_code == 0
    assert "AFFIBODY" in preview.output
    assert "source=auto" not in preview.output


def test_stress_two_separate_user_chains_export(tmp_path: Path) -> None:
    runner = CliRunner()
    foldspec = tmp_path / "test_02.foldspec.json"
    export = tmp_path / "test_02.afserver.json"

    build = runner.invoke(
        app,
        [
            "build",
            "Model the affibody and cargo as separate chains in a complex.",
            "--fasta",
            f"AFFIBODY={AFFIBODY_FASTA}",
            "--fasta",
            f"CARGO={CARGO_FASTA}",
            "--assembly",
            "separate_chains",
            "--out",
            str(foldspec),
        ],
    )

    assert build.exit_code == 0
    payload = _read_json(foldspec)
    assert payload["assembly"] == "separate_chains"
    assert len(payload["chains"]) == 2
    assert "linkers" not in payload or payload["linkers"] == []
    assert [entry["source"] for entry in payload["sequence_registry"]] == ["user", "user"]

    exported = runner.invoke(
        app,
        [
            "export",
            str(foldspec),
            "--backend",
            "alphafoldserver",
            "--out",
            str(export),
        ],
    )

    assert exported.exit_code == 0
    server_payload = _read_json(export)[0]
    assert len(server_payload["sequences"]) == 2


def test_stress_explicit_fusion_keeps_user_sequences_and_expands_linker(
    tmp_path: Path,
) -> None:
    runner = CliRunner()
    foldspec = tmp_path / "test_03.foldspec.json"
    export = tmp_path / "test_03.afserver.json"

    build = runner.invoke(
        app,
        [
            "build",
            "Fuse the cargo to the C-terminus of the affibody with a GGGGSx3 linker.",
            "--fasta",
            f"AFFIBODY={AFFIBODY_FASTA}",
            "--fasta",
            f"CARGO={CARGO_FASTA}",
            "--assembly",
            "fusion",
            "--linker",
            "GGGGSx3",
            "--out",
            str(foldspec),
        ],
    )

    assert build.exit_code == 0
    payload = _read_json(foldspec)
    assert payload["assembly"] == "fusion"
    assert len(payload["chains"]) == 1
    assert payload["chains"][0]["segments"] == [
        {"type": "user_sequence", "ref": "SEQ_AFFIBODY"},
        {"type": "linker", "pattern": "GGGGSx3"},
        {"type": "user_sequence", "ref": "SEQ_CARGO"},
    ]
    assert payload["linkers"][0]["sequence"] == "GGGGSGGGGSGGGGS"
    assert [entry["sequence"] for entry in payload["sequence_registry"]] == [
        AFFIBODY_SEQUENCE,
        CARGO_SEQUENCE,
    ]

    exported = runner.invoke(
        app,
        [
            "export",
            str(foldspec),
            "--backend",
            "alphafoldserver",
            "--out",
            str(export),
        ],
    )

    assert exported.exit_code == 0


def test_stress_ambiguous_connect_defaults_to_separate_and_override_fuses(
    tmp_path: Path,
) -> None:
    runner = CliRunner()
    ambiguous = tmp_path / "test_04.foldspec.json"
    override = tmp_path / "test_04_override.foldspec.json"

    result = runner.invoke(
        app,
        [
            "build",
            "Connect the affibody and cargo and model them.",
            "--fasta",
            f"AFFIBODY={AFFIBODY_FASTA}",
            "--fasta",
            f"CARGO={CARGO_FASTA}",
            "--out",
            str(ambiguous),
        ],
    )

    assert result.exit_code == 0
    payload = _read_json(ambiguous)
    assert payload["assembly"] == "separate_chains"
    assert payload["ambiguous"] is True
    assert "ambiguous" in result.output.lower()
    assert len(payload["chains"]) == 2

    fused = runner.invoke(
        app,
        [
            "build",
            "Connect the affibody and cargo and model them.",
            "--fasta",
            f"AFFIBODY={AFFIBODY_FASTA}",
            "--fasta",
            f"CARGO={CARGO_FASTA}",
            "--assembly",
            "fusion",
            "--linker",
            "GGGGSx3",
            "--out",
            str(override),
        ],
    )

    assert fused.exit_code == 0
    assert _read_json(override)["assembly"] == "fusion"


def test_stress_fusion_requires_linker_or_explicit_defaults(tmp_path: Path) -> None:
    runner = CliRunner()
    missing = tmp_path / "test_05.foldspec.json"
    defaulted = tmp_path / "test_05_defaults.foldspec.json"

    result = runner.invoke(
        app,
        [
            "build",
            "Fuse the affibody to the cargo.",
            "--fasta",
            f"AFFIBODY={AFFIBODY_FASTA}",
            "--fasta",
            f"CARGO={CARGO_FASTA}",
            "--assembly",
            "fusion",
            "--out",
            str(missing),
        ],
    )

    assert result.exit_code == 2
    assert "--linker or --allow-defaults" in result.output

    default_result = runner.invoke(
        app,
        [
            "build",
            "Fuse the affibody to the cargo.",
            "--fasta",
            f"AFFIBODY={AFFIBODY_FASTA}",
            "--fasta",
            f"CARGO={CARGO_FASTA}",
            "--assembly",
            "fusion",
            "--allow-defaults",
            "--out",
            str(defaulted),
        ],
    )

    assert default_result.exit_code == 0
    payload = _read_json(defaulted)
    assert payload["linkers"][0]["syntax"] == "GGGGSx3"
    assert "default linker GGGGSx3 applied" in json.dumps(payload["warnings"])


def test_stress_mock_resolve_accession_and_federated_her2_are_ranked() -> None:
    runner = CliRunner()

    accession = runner.invoke(
        app,
        [
            "resolve",
            "P04626",
            "--sources",
            "local,uniprot,ncbi,rcsb",
            "--limit-per-source",
            "5",
            "--mock",
        ],
    )

    assert accession.exit_code == 0
    assert "[uniprot reviewed" in accession.output
    assert "P04626" in accession.output
    assert "Homo sapiens" in accession.output
    assert "rank=" in accession.output
    assert "https://www.uniprot.org/uniprotkb/P04626/entry" in accession.output

    her2 = runner.invoke(
        app,
        [
            "resolve",
            "human HER2 extracellular domain sequence",
            "--sources",
            "local,uniprot,ncbi,rcsb",
            "--limit-per-source",
            "10",
            "--mock",
        ],
    )

    assert her2.exit_code == 0
    first_line = _candidate_lines(her2.output)[0]
    assert "P04626" in first_line
    assert "uniprot reviewed" in first_line
    assert "ncbi RefSeq" in first_line
    assert "rcsb" in first_line
    assert "rank=" in first_line
    assert "score=" not in first_line


def test_stress_local_registry_priority_and_no_raw_sequence_logging(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    runner = CliRunner()
    monkeypatch.setenv("HOME", str(tmp_path / "home"))

    add = runner.invoke(
        app,
        [
            "registry",
            "add",
            "LAB_AFFIBODY",
            "--fasta",
            str(AFFIBODY_FASTA),
            "--alias",
            "lab affibody",
            "--tag",
            "test",
        ],
    )
    assert add.exit_code == 0

    result = runner.invoke(
        app,
        [
            "resolve",
            "lab affibody",
            "--sources",
            "local,uniprot,ncbi,rcsb",
            "--limit-per-source",
            "5",
            "--mock",
        ],
    )

    assert result.exit_code == 0
    first_line = _candidate_lines(result.output)[0]
    assert "[local]" in first_line
    assert "LAB_AFFIBODY" in first_line
    assert AFFIBODY_SEQUENCE not in result.output


def test_stress_auto_found_sequence_blocks_export_until_allowed(tmp_path: Path) -> None:
    runner = CliRunner()
    foldspec = tmp_path / "test_09.foldspec.json"
    export = tmp_path / "test_09.afserver.json"
    allowed_export = tmp_path / "test_09_allowed.afserver.json"

    build = runner.invoke(
        app,
        [
            "build",
            "Model HER2 extracellular domain fused to ZHER2:342 with a flexible linker.",
            "--assembly",
            "fusion",
            "--allow-defaults",
            "--mock",
            "--out",
            str(foldspec),
        ],
    )

    assert build.exit_code == 0
    payload = _read_json(foldspec)
    auto_entries = [entry for entry in payload["sequence_registry"] if entry["source"] == "auto"]
    assert auto_entries
    assert auto_entries[0]["verified"] is False

    preview = runner.invoke(app, ["preview", str(foldspec)])

    assert preview.exit_code == 0
    assert "Auto-found candidate sequences" in preview.output
    assert "unverified, confirm before export" in preview.output

    blocked = runner.invoke(
        app,
        [
            "export",
            str(foldspec),
            "--backend",
            "alphafoldserver",
            "--out",
            str(export),
        ],
    )

    assert blocked.exit_code == 2
    assert "unverified auto-found sequences" in blocked.output

    allowed = runner.invoke(
        app,
        [
            "export",
            str(foldspec),
            "--backend",
            "alphafoldserver",
            "--out",
            str(allowed_export),
            "--allow-auto-sequence",
        ],
    )

    assert allowed.exit_code == 0
    assert allowed_export.exists()


def test_stress_mixed_fusion_plus_separate_chain_builds_and_exports(
    tmp_path: Path,
) -> None:
    runner = CliRunner()
    foldspec = tmp_path / "test_10.foldspec.json"
    export = tmp_path / "test_10.afserver.json"

    result = runner.invoke(
        app,
        [
            "build",
            (
                "Build a model where human HER2 extracellular domain is fused to my "
                "affibody sequence with GGGGSx3, but also include a separate cargo chain. "
                "If HER2 is found in multiple places, prefer a reviewed human sequence. "
                "Use my provided sequences for the affibody and cargo."
            ),
            "--fasta",
            f"AFFIBODY={AFFIBODY_FASTA}",
            "--fasta",
            f"CARGO={CARGO_FASTA}",
            "--sources",
            "local,uniprot,ncbi,rcsb",
            "--assembly",
            "fusion",
            "--linker",
            "GGGGSx3",
            "--mock",
            "--out",
            str(foldspec),
        ],
    )

    assert result.exit_code == 0
    payload = _read_json(foldspec)
    assert payload["assembly"] == "fusion"
    assert len(payload["chains"]) == 2
    assert payload["chains"][0]["segments"] == [
        {"type": "resolved", "ref": "SEQ_P04626"},
        {"type": "linker", "pattern": "GGGGSx3"},
        {"type": "user_sequence", "ref": "SEQ_AFFIBODY"},
    ]
    assert payload["chains"][1]["segments"] == [{"type": "user_sequence", "ref": "SEQ_CARGO"}]

    preview = runner.invoke(app, ["preview", str(foldspec)])

    assert preview.exit_code == 0
    assert "A: protein" in preview.output
    assert "Receptor tyrosine-protein kinase erbB-2 extracellular domain" in preview.output
    assert "linker: GGGGSx3" in preview.output
    assert "AFFIBODY" in preview.output
    assert "B: protein" in preview.output
    assert "CARGO" in preview.output

    exported = runner.invoke(
        app,
        [
            "export",
            str(foldspec),
            "--backend",
            "alphafoldserver",
            "--out",
            str(export),
        ],
    )

    assert exported.exit_code == 0
    server_sequences = _read_json(export)[0]["sequences"]
    assert len(server_sequences) == 2
    assert server_sequences[0]["proteinChain"]["sequence"] == (
        HER2_ECD_TOY + "GGGGSGGGGSGGGGS" + AFFIBODY_SEQUENCE
    )
    assert server_sequences[1]["proteinChain"]["sequence"] == CARGO_SEQUENCE


def _read_json(path: Path) -> object:
    return json.loads(path.read_text(encoding="utf-8"))


def _candidate_lines(output: str) -> list[str]:
    return [line for line in output.splitlines() if line[:2].rstrip(".").isdigit()]
