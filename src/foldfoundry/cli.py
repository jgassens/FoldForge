"""FoldFoundry command-line interface."""

import shlex
from pathlib import Path
from typing import Annotated, NoReturn

import typer
from pydantic import ValidationError
from rich.console import Console

from foldfoundry.backends.alphafold3 import write_af3_json
from foldfoundry.backends.alphafold_server import (
    ALPHAFOLD_SERVER_URL,
    write_alphafold_server_json,
)
from foldfoundry.browser.carbonyl import (
    build_carbonyl_command,
    find_carbonyl_executable,
    launch_carbonyl_session,
    prepare_carbonyl_session,
)
from foldfoundry.errors import (
    BrowserLaunchError,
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


@app.command("server")
def server_command(
    job: Annotated[Path, typer.Argument(help="Path to a FoldSpec YAML file.")],
    out: Annotated[Path, typer.Option("--out", help="AlphaFold Server JSON output path.")],
    force: Annotated[
        bool,
        typer.Option("--force", help="Overwrite an existing output file."),
    ] = False,
    open_browser: Annotated[
        bool,
        typer.Option("--open", help="Open AlphaFold Server for manual JSON upload."),
    ] = False,
) -> None:
    """Prepare an AlphaFold Server JSON file for manual upload."""
    spec = _load_or_exit(job)
    try:
        write_alphafold_server_json(spec, out, force=force)
    except ExportError as exc:
        _exit_export_error(str(exc))

    console.print(f"OK: wrote AlphaFold Server upload JSON to {out}.")
    console.print(
        f"Upload it manually with AlphaFold Server's Upload JSON flow: {ALPHAFOLD_SERVER_URL}"
    )
    if open_browser:
        _open_alphafold_server()


@app.command("browser")
def browser_command(
    job: Annotated[Path, typer.Argument(help="Path to a FoldSpec YAML file.")],
    out_dir: Annotated[
        Path | None,
        typer.Option("--out-dir", help="Browser session artifact directory."),
    ] = None,
    carbonyl: Annotated[
        str,
        typer.Option("--carbonyl", help="Carbonyl executable name or path."),
    ] = "carbonyl",
    force: Annotated[
        bool,
        typer.Option("--force", help="Overwrite existing browser session artifacts."),
    ] = False,
    dry_run: Annotated[
        bool,
        typer.Option("--dry-run", help="Prepare artifacts and print the command only."),
    ] = False,
) -> None:
    """Open a user-operated Carbonyl session for AlphaFold Server."""
    spec = _load_or_exit(job)
    try:
        session = prepare_carbonyl_session(spec, source_job=job, output_dir=out_dir, force=force)
    except ExportError as exc:
        _exit_export_error(str(exc))

    executable = carbonyl if dry_run else _find_carbonyl_or_exit(carbonyl)
    command = build_carbonyl_command(executable, session)
    console.print(f"OK: prepared Carbonyl browser session in {session.session_dir}.")
    console.print(f"Upload JSON: {session.upload_json}")
    console.print(f"Upload JSON absolute path: {session.upload_json.resolve()}")
    console.print(f"Debug bundle: {session.debug_dir}")
    console.print("Manual only: FoldForge will not upload, click, submit, scrape, or poll jobs.")
    console.print(
        "Carbonyl may not expose a usable native file picker; use the absolute path above "
        "when a file path prompt or path-injection workflow is needed."
    )
    if _should_warn_google_oauth(executable):
        console.print(
            "Google Sign-In may reject plain Carbonyl; try "
            "`--carbonyl carbonyl-stealth` if login is blocked."
        )
    console.print("Command: " + shlex.join(command))
    if dry_run:
        return

    try:
        launch_carbonyl_session(session, executable=executable)
    except BrowserLaunchError as exc:
        _exit_export_error(str(exc))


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


def _find_carbonyl_or_exit(executable: str) -> str:
    try:
        return find_carbonyl_executable(executable)
    except BrowserLaunchError as exc:
        _exit_export_error(str(exc))


def _should_warn_google_oauth(executable: str) -> bool:
    return "stealth" not in Path(executable).name


def _open_alphafold_server() -> None:
    import webbrowser

    webbrowser.open(ALPHAFOLD_SERVER_URL)


if __name__ == "__main__":
    app()
