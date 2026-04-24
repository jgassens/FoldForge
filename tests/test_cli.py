"""Integration-style CLI tests."""

import json
from pathlib import Path

from typer.testing import CliRunner

from foldfoundry.cli import app

FIXTURES = Path(__file__).parent / "fixtures"
SNAPSHOTS = Path(__file__).parent / "snapshots"


def test_validate_succeeds_on_valid_yaml() -> None:
    runner = CliRunner()
    result = runner.invoke(app, ["validate", str(FIXTURES / "simple_protein.yaml")])

    assert result.exit_code == 0
    assert "valid FoldForge FoldSpec" in result.output


def test_validate_fails_on_invalid_yaml() -> None:
    runner = CliRunner()
    result = runner.invoke(app, ["validate", str(FIXTURES / "invalid_duplicate_ids.yaml")])

    assert result.exit_code == 1
    assert "validation error" in result.output
    assert "entity IDs must be unique" in result.output


def test_export_writes_deterministic_json(tmp_path: Path) -> None:
    runner = CliRunner()
    out = tmp_path / "input.json"

    result = runner.invoke(
        app,
        [
            "export",
            str(FIXTURES / "simple_protein.yaml"),
            "--backend",
            "alphafold3",
            "--out",
            str(out),
        ],
    )

    assert result.exit_code == 0
    assert out.read_text(encoding="utf-8") == (SNAPSHOTS / "simple_protein_af3.json").read_text(
        encoding="utf-8"
    )


def test_export_fails_on_backend_mismatch(tmp_path: Path) -> None:
    runner = CliRunner()
    out = tmp_path / "input.json"

    result = runner.invoke(
        app,
        [
            "export",
            str(FIXTURES / "simple_protein.yaml"),
            "--backend",
            "colabfold",
            "--out",
            str(out),
        ],
    )

    assert result.exit_code == 1
    assert "does not match YAML backend" in result.output


def test_export_fails_when_output_exists(tmp_path: Path) -> None:
    runner = CliRunner()
    out = tmp_path / "input.json"
    out.write_text("{}", encoding="utf-8")

    result = runner.invoke(
        app,
        [
            "export",
            str(FIXTURES / "simple_protein.yaml"),
            "--backend",
            "alphafold3",
            "--out",
            str(out),
        ],
    )

    assert result.exit_code == 2
    assert "file exists" in result.output


def test_export_force_overwrites_existing_output(tmp_path: Path) -> None:
    runner = CliRunner()
    out = tmp_path / "input.json"
    out.write_text("{}", encoding="utf-8")

    result = runner.invoke(
        app,
        [
            "export",
            str(FIXTURES / "simple_protein.yaml"),
            "--backend",
            "alphafold3",
            "--out",
            str(out),
            "--force",
        ],
    )

    assert result.exit_code == 0
    assert json.loads(out.read_text(encoding="utf-8"))["dialect"] == "alphafold3"


def test_export_rejects_directory_output(tmp_path: Path) -> None:
    runner = CliRunner()

    result = runner.invoke(
        app,
        [
            "export",
            str(FIXTURES / "simple_protein.yaml"),
            "--backend",
            "alphafold3",
            "--out",
            str(tmp_path),
        ],
    )

    assert result.exit_code == 2
    assert "not a directory" in result.output


def test_run_dry_run_prepares_input_and_prints_command(tmp_path: Path) -> None:
    runner = CliRunner()
    run_dir = tmp_path / "run"

    result = runner.invoke(
        app,
        [
            "run",
            str(FIXTURES / "af3_dry_run.yaml"),
            "--backend",
            "alphafold3-local",
            "--dry-run",
            "--out-dir",
            str(run_dir),
        ],
    )

    assert result.exit_code == 0
    assert (run_dir / "input.json").exists()
    assert "docker run --rm" in result.output
    assert "--json_path=/root/af_input/input.json" in result.output


def test_run_requires_dry_run_flag(tmp_path: Path) -> None:
    runner = CliRunner()
    run_dir = tmp_path / "run"

    result = runner.invoke(
        app,
        [
            "run",
            str(FIXTURES / "af3_dry_run.yaml"),
            "--backend",
            "alphafold3-local",
            "--out-dir",
            str(run_dir),
        ],
    )

    assert result.exit_code == 2
    assert "pass --dry-run" in result.output
    assert not (run_dir / "input.json").exists()


def test_run_rejects_unsupported_runner_backend(tmp_path: Path) -> None:
    runner = CliRunner()

    result = runner.invoke(
        app,
        [
            "run",
            str(FIXTURES / "af3_dry_run.yaml"),
            "--backend",
            "alphafold3",
            "--dry-run",
            "--out-dir",
            str(tmp_path / "run"),
        ],
    )

    assert result.exit_code == 1
    assert "unsupported runner backend" in result.output


def test_run_rejects_output_dir_mismatch(tmp_path: Path) -> None:
    runner = CliRunner()

    result = runner.invoke(
        app,
        [
            "run",
            str(FIXTURES / "af3_dry_run_with_output_dir.yaml"),
            "--backend",
            "alphafold3-local",
            "--dry-run",
            "--out-dir",
            str(tmp_path / "different"),
        ],
    )

    assert result.exit_code == 1
    assert "CLI --out-dir must match YAML output_dir" in result.output


def test_run_force_overwrites_generated_input(tmp_path: Path) -> None:
    runner = CliRunner()
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    (run_dir / "input.json").write_text("{}", encoding="utf-8")

    result = runner.invoke(
        app,
        [
            "run",
            str(FIXTURES / "af3_dry_run.yaml"),
            "--backend",
            "alphafold3-local",
            "--dry-run",
            "--out-dir",
            str(run_dir),
            "--force",
        ],
    )

    assert result.exit_code == 0
    assert json.loads((run_dir / "input.json").read_text(encoding="utf-8"))["version"] == 4


def test_summarize_prints_af3_result_summary() -> None:
    runner = CliRunner()

    result = runner.invoke(
        app,
        ["summarize", str(FIXTURES / "af3_outputs" / "hello_fold")],
    )

    assert result.exit_code == 0
    assert "job\tbackend\trank\tseed\tsample\tranking_score" in result.output
    assert "hello_fold\talphafold3\t1\t1234\t1\t0.910\t92.000" in result.output


def test_summarize_fails_on_invalid_af3_result_dir() -> None:
    runner = CliRunner()

    result = runner.invoke(
        app,
        ["summarize", str(FIXTURES / "af3_outputs" / "missing_ranking")],
    )

    assert result.exit_code == 2
    assert "result error" in result.output
    assert "missing" in result.output


def test_server_writes_alphafold_server_json(tmp_path: Path) -> None:
    runner = CliRunner()
    out = tmp_path / "server.json"

    result = runner.invoke(
        app,
        ["server", str(FIXTURES / "simple_protein.yaml"), "--out", str(out)],
    )

    assert result.exit_code == 0
    assert "AlphaFold Server upload JSON" in result.output
    assert json.loads(out.read_text(encoding="utf-8"))[0]["dialect"] == "alphafoldserver"


def test_server_fails_for_smiles_ligand(tmp_path: Path) -> None:
    runner = CliRunner()

    result = runner.invoke(
        app,
        ["server", str(FIXTURES / "protein_ligand_smiles.yaml"), "--out", str(tmp_path / "x.json")],
    )

    assert result.exit_code == 2
    assert "does not support SMILES" in result.output


def test_browser_dry_run_prepares_carbonyl_session(tmp_path: Path) -> None:
    runner = CliRunner()
    out_dir = tmp_path / "browser"

    result = runner.invoke(
        app,
        [
            "browser",
            str(FIXTURES / "simple_protein.yaml"),
            "--out-dir",
            str(out_dir),
            "--dry-run",
        ],
    )

    assert result.exit_code == 0
    assert "prepared Carbonyl browser session" in result.output
    assert f"Upload JSON absolute path: {(out_dir / 'alphafold_server.json').resolve()}" in (
        result.output
    )
    assert "may not expose a usable native file picker" in result.output
    assert "Google Sign-In may reject plain Carbonyl" in result.output
    assert "carbonyl https://alphafoldserver.com/" in result.output
    assert (
        json.loads((out_dir / "alphafold_server.json").read_text(encoding="utf-8"))[0]["dialect"]
        == "alphafoldserver"
    )
    assert (out_dir / "debug" / "session.json").exists()


def test_browser_dry_run_with_stealth_suppresses_oauth_warning(tmp_path: Path) -> None:
    runner = CliRunner()

    result = runner.invoke(
        app,
        [
            "browser",
            str(FIXTURES / "simple_protein.yaml"),
            "--out-dir",
            str(tmp_path / "browser"),
            "--dry-run",
            "--carbonyl",
            "carbonyl-stealth",
        ],
    )

    assert result.exit_code == 0
    assert "Google Sign-In may reject plain Carbonyl" not in result.output
    assert "carbonyl-stealth https://alphafoldserver.com/" in result.output


def test_browser_dry_run_rejects_smiles_ligand(tmp_path: Path) -> None:
    runner = CliRunner()

    result = runner.invoke(
        app,
        [
            "browser",
            str(FIXTURES / "protein_ligand_smiles.yaml"),
            "--out-dir",
            str(tmp_path / "browser"),
            "--dry-run",
        ],
    )

    assert result.exit_code == 2
    assert "does not support SMILES" in result.output
