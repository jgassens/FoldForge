"""AlphaFold 3 local dry-run command preparation."""

import shlex
from dataclasses import dataclass
from pathlib import Path

from foldfoundry.backends.alphafold3 import write_af3_json
from foldfoundry.errors import ExportError
from foldfoundry.models import FoldSpec

CONTAINER_INPUT_DIR = "/root/af_input"
CONTAINER_OUTPUT_DIR = "/root/af_output"
CONTAINER_MODEL_DIR = "/root/models"
CONTAINER_DATABASE_DIR = "/root/public_databases"


@dataclass(frozen=True, slots=True)
class Af3DryRun:
    """Prepared AlphaFold 3 dry-run artifacts and command."""

    run_dir: Path
    input_json: Path
    output_dir: Path
    command: str


def prepare_af3_dry_run(
    spec: FoldSpec,
    *,
    output_dir: Path | None = None,
    force: bool = False,
) -> Af3DryRun:
    """Write AF3 input JSON and render the Docker command without executing it."""
    if spec.backend != "alphafold3":
        raise ExportError(f"backend {spec.backend!r} cannot be run with alphafold3-local")
    if spec.run.mode != "dry_run":
        raise ExportError("run.mode must be dry_run for alphafold3-local")

    run_dir = _select_run_dir(spec, output_dir)
    if run_dir.exists() and not run_dir.is_dir():
        raise ExportError(f"{run_dir}: run output must be a directory")

    input_json = run_dir / "input.json"
    af3_output_dir = run_dir / "output"
    write_af3_json(spec, input_json, force=force)
    af3_output_dir.mkdir(parents=True, exist_ok=True)

    command = render_af3_docker_command(
        input_dir=run_dir,
        output_dir=af3_output_dir,
        model_dir=_required(spec.run.model_dir, "model_dir"),
        database_dir=_required(spec.run.database_dir, "database_dir"),
        container_image=spec.run.container_image,
    )
    return Af3DryRun(
        run_dir=run_dir,
        input_json=input_json,
        output_dir=af3_output_dir,
        command=command,
    )


def render_af3_docker_command(
    *,
    input_dir: Path,
    output_dir: Path,
    model_dir: str,
    database_dir: str,
    container_image: str,
) -> str:
    """Render a shell-safe Docker command for AlphaFold 3."""
    tokens = [
        "docker",
        "run",
        "--rm",
        "--volume",
        f"{input_dir}:{CONTAINER_INPUT_DIR}:ro",
        "--volume",
        f"{output_dir}:{CONTAINER_OUTPUT_DIR}",
        "--volume",
        f"{model_dir}:{CONTAINER_MODEL_DIR}:ro",
        "--volume",
        f"{database_dir}:{CONTAINER_DATABASE_DIR}:ro",
        "--gpus",
        "all",
        container_image,
        "python",
        "run_alphafold.py",
        f"--json_path={CONTAINER_INPUT_DIR}/input.json",
        f"--model_dir={CONTAINER_MODEL_DIR}",
        f"--db_dir={CONTAINER_DATABASE_DIR}",
        f"--output_dir={CONTAINER_OUTPUT_DIR}",
    ]
    return shlex.join(tokens)


def _select_run_dir(spec: FoldSpec, output_dir: Path | None) -> Path:
    if output_dir is not None:
        return output_dir.expanduser().resolve()
    if spec.run.output_dir is not None:
        return Path(spec.run.output_dir).expanduser().resolve()
    return (Path("runs") / spec.name).resolve()


def _required(value: str | None, field_name: str) -> str:
    if value is None:
        raise ExportError(f"run.{field_name} is required")
    return value
