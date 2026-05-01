"""Tests for AlphaFold 3 dry-run command preparation."""

import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from foldfoundry.io.yaml_io import load_fold_spec
from foldfoundry.models import FoldSpec
from foldfoundry.runners.alphafold3 import prepare_af3_dry_run, render_af3_docker_command

FIXTURES = Path(__file__).parent / "fixtures"


def test_prepare_dry_run_writes_input_and_command(tmp_path: Path) -> None:
    spec = load_fold_spec(FIXTURES / "af3_dry_run.yaml")
    run_dir = tmp_path / "run"

    dry_run = prepare_af3_dry_run(spec, output_dir=run_dir)

    assert dry_run.run_dir == run_dir
    assert dry_run.input_json == run_dir / "input.json"
    assert dry_run.output_dir == run_dir / "output"
    assert dry_run.input_json.exists()
    assert dry_run.output_dir.is_dir()
    assert json.loads(dry_run.input_json.read_text(encoding="utf-8"))["dialect"] == "alphafold3"
    assert dry_run.command == (
        f"docker run --rm --volume {run_dir}:/root/af_input:ro "
        f"--volume {run_dir / 'output'}:/root/af_output "
        "--volume /models/af3:/root/models:ro "
        "--volume /databases/af3:/root/public_databases:ro "
        "--gpus all alphafold3:test python run_alphafold.py "
        "--json_path=/root/af_input/input.json --model_dir=/root/models "
        "--db_dir=/root/public_databases --output_dir=/root/af_output"
    )


def test_prepare_dry_run_uses_yaml_output_dir(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    spec = load_fold_spec(FIXTURES / "af3_dry_run_with_output_dir.yaml")

    dry_run = prepare_af3_dry_run(spec, force=True)

    assert dry_run.run_dir == tmp_path / "runs" / "from_yaml"
    assert dry_run.input_json == tmp_path / "runs" / "from_yaml" / "input.json"


def test_prepare_dry_run_resolves_default_run_dir(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    spec = load_fold_spec(FIXTURES / "af3_dry_run.yaml")

    dry_run = prepare_af3_dry_run(spec, force=True)

    assert dry_run.run_dir == tmp_path / "runs" / "dry_run_protein"
    assert f"{dry_run.run_dir}:/root/af_input:ro" in dry_run.command


def test_dry_run_requires_model_and_database_dirs() -> None:
    with pytest.raises(ValidationError, match="dry_run requires model_dir, database_dir"):
        FoldSpec.model_validate(
            {
                "name": "missing_paths",
                "backend": "alphafold3",
                "seeds": [1],
                "entities": [{"id": "A", "type": "protein", "sequence": "MKT"}],
                "run": {"mode": "dry_run"},
            }
        )


def test_render_command_quotes_paths_with_spaces() -> None:
    command = render_af3_docker_command(
        input_dir=Path("/tmp/af input"),
        output_dir=Path("/tmp/af output"),
        model_dir="/tmp/af models",
        database_dir="/tmp/af db",
        container_image="alphafold3:test",
    )

    assert "'/tmp/af input:/root/af_input:ro'" in command
    assert "'/tmp/af models:/root/models:ro'" in command
