"""FoldFoundry command-line interface."""

from pathlib import Path
from typing import Annotated, NoReturn

import typer
from pydantic import ValidationError
from rich.console import Console

from foldfoundry.backends.alphafold3 import write_af3_json
from foldfoundry.errors import (
    ExportError,
    ResultParseError,
    YamlLoadError,
    format_validation_errors,
)
from foldfoundry.io.yaml_io import load_fold_spec
from foldfoundry.models import FoldSpec
from foldfoundry.results.alphafold3 import format_af3_summary, parse_af3_results
from foldfoundry.runners.alphafold3 import prepare_af3_dry_run

app = typer.Typer(
    help="FoldForge prepares validated structure-prediction job inputs.",
    no_args_is_help=True,
)
console = Console(soft_wrap=True)
err_console = Console(stderr=True, soft_wrap=True)


@app.command("validate")
def validate_command(
    job: Annotated[Path, typer.Argument(help="Path to a FoldSpec YAML file.")],
) -> None:
    """Validate a FoldSpec YAML file."""
    spec = _load_or_exit(job)
    console.print(f"OK: {job} is a valid FoldForge FoldSpec for {spec.backend}.")


@app.command("export")
def export_command(
    job: Annotated[Path, typer.Argument(help="Path to a FoldSpec YAML file.")],
    backend: Annotated[str, typer.Option("--backend", help="Backend to export for.")],
    out: Annotated[Path, typer.Option("--out", help="Output JSON file path.")],
    force: Annotated[
        bool,
        typer.Option("--force", help="Overwrite an existing output file."),
    ] = False,
) -> None:
    """Export a validated FoldSpec to a backend-native input file."""
    spec = _load_or_exit(job)
    if backend != spec.backend:
        _exit_validation_error(
            f"backend: CLI backend {backend!r} does not match YAML backend {spec.backend!r}"
        )

    if backend != "alphafold3":
        _exit_validation_error(f"backend: unsupported backend {backend!r}")

    try:
        write_af3_json(spec, out, force=force)
    except ExportError as exc:
        _exit_export_error(str(exc))

    console.print(f"OK: wrote AlphaFold 3 JSON to {out}.")


@app.command("run")
def run_command(
    job: Annotated[Path, typer.Argument(help="Path to a FoldSpec YAML file.")],
    backend: Annotated[str, typer.Option("--backend", help="Runner backend to preview.")],
    dry_run: Annotated[
        bool,
        typer.Option("--dry-run", help="Preview the command without executing it."),
    ] = False,
    out_dir: Annotated[
        Path | None,
        typer.Option("--out-dir", help="Run artifact directory."),
    ] = None,
    force: Annotated[
        bool,
        typer.Option("--force", help="Overwrite an existing generated input.json."),
    ] = False,
) -> None:
    """Prepare a validated local AF3 dry run and print the command."""
    spec = _load_or_exit(job)
    if backend != "alphafold3-local":
        _exit_validation_error(f"backend: unsupported runner backend {backend!r}")
    if spec.backend != "alphafold3":
        _exit_validation_error(f"backend: runner {backend!r} requires YAML backend 'alphafold3'")
    if spec.run.mode != "dry_run":
        _exit_validation_error("run.mode: run command requires mode 'dry_run'")
    if not dry_run:
        _exit_export_error("run currently supports command preview only; pass --dry-run")
    if (
        out_dir is not None
        and spec.run.output_dir is not None
        and out_dir != Path(spec.run.output_dir)
    ):
        _exit_validation_error("run.output_dir: CLI --out-dir must match YAML output_dir")

    try:
        dry_run_plan = prepare_af3_dry_run(spec, output_dir=out_dir, force=force)
    except ExportError as exc:
        _exit_export_error(str(exc))

    console.print(f"OK: prepared AlphaFold 3 dry run in {dry_run_plan.run_dir}.")
    console.print(dry_run_plan.command)


@app.command("summarize")
def summarize_command(
    run_dir: Annotated[Path, typer.Argument(help="Path to an AlphaFold 3 output directory.")],
) -> None:
    """Summarize an AlphaFold 3 output directory."""
    try:
        summary = parse_af3_results(run_dir)
    except ResultParseError as exc:
        _exit_result_error(str(exc))

    typer.echo(format_af3_summary(summary))


def _load_or_exit(job: Path) -> FoldSpec:
    try:
        return load_fold_spec(job)
    except YamlLoadError as exc:
        _exit_validation_error(str(exc))
    except ValidationError as exc:
        for message in format_validation_errors(exc):
            err_console.print(f"validation error: {message}")
        raise typer.Exit(1) from exc


def _exit_validation_error(message: str) -> NoReturn:
    err_console.print(f"validation error: {message}")
    raise typer.Exit(1)


def _exit_export_error(message: str) -> NoReturn:
    err_console.print(f"export error: {message}")
    raise typer.Exit(2)


def _exit_result_error(message: str) -> NoReturn:
    err_console.print(f"result error: {message}")
    raise typer.Exit(2)


if __name__ == "__main__":
    app()
