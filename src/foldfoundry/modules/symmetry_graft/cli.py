"""CLI command groups for the symmetry-graft module."""

import json
from pathlib import Path
from typing import Annotated, Any, NoReturn

import typer
from rich.console import Console

from foldfoundry.errors import ExportError, StructureError
from foldfoundry.io.json_io import write_json

symmetry_app = typer.Typer(help="Inspect and expand structure symmetry metadata.")
graft_app = typer.Typer(
    help="Prepare and apply symmetry-preserving graft workflows.",
    no_args_is_help=True,
)
console = Console(soft_wrap=True)
err_console = Console(stderr=True, soft_wrap=True)


@symmetry_app.command("inspect")
def symmetry_inspect_command(
    structure_file: Annotated[
        Path,
        typer.Argument(
            exists=True,
            file_okay=True,
            dir_okay=False,
            readable=True,
            help="Path to a PDB, .cif, or .mmcif structure file.",
        ),
    ],
    json_output: Annotated[
        bool,
        typer.Option("--json", help="Print the machine-readable inspection report as JSON."),
    ] = False,
    out: Annotated[
        Path | None,
        typer.Option("--out", help="Optional JSON report output path."),
    ] = None,
    force: Annotated[
        bool,
        typer.Option("--force", help="Overwrite --out if it exists."),
    ] = False,
) -> None:
    """Inspect biological assembly, NCS, crystal, and deposited-coordinate metadata."""
    from foldfoundry.modules.symmetry_graft.symmetry import inspect_structure

    try:
        report = inspect_structure(structure_file)
    except StructureError as exc:
        _exit_structure_error(str(exc))

    payload = report.model_dump(mode="json", exclude_none=True)
    if out is not None:
        try:
            write_json(
                payload,
                out,
                force=force,
                sort_keys=True,
                error_label="could not write symmetry report",
            )
        except ExportError as exc:
            _exit_export_error(str(exc))
        console.print(f"OK: wrote symmetry report to {out}.")

    if json_output:
        console.print(json.dumps(payload, indent=2, sort_keys=True))
        return

    _print_symmetry_report_summary(report)


@symmetry_app.command("expand")
def symmetry_expand_command(
    structure_file: Annotated[
        Path,
        typer.Argument(
            exists=True,
            file_okay=True,
            dir_okay=False,
            readable=True,
            help="Path to a PDB, .cif, or .mmcif structure file.",
        ),
    ],
    assembly_id: Annotated[
        str | None,
        typer.Option("--assembly-id", help="Biological assembly ID to expand."),
    ] = None,
    out: Annotated[
        Path,
        typer.Option("--out", help="Output mmCIF path for the expanded biological assembly."),
    ] = Path("engineered_assembly.cif"),
    report_out: Annotated[
        Path | None,
        typer.Option("--report-out", help="Optional JSON summary output path."),
    ] = None,
    json_output: Annotated[
        bool,
        typer.Option("--json", help="Print the machine-readable expansion summary as JSON."),
    ] = False,
    force: Annotated[
        bool,
        typer.Option("--force", help="Overwrite output files if they exist."),
    ] = False,
) -> None:
    """Expand one biological assembly and write a source-frame mmCIF artifact."""
    from foldfoundry.modules.symmetry_graft.assembly import expand_biological_assembly_file
    from foldfoundry.modules.symmetry_graft.structure_io import write_atom_records_mmcif

    try:
        atoms, result, coordinate_frame = expand_biological_assembly_file(
            structure_file,
            assembly_id=assembly_id,
        )
        output_path = write_atom_records_mmcif(
            atoms,
            out,
            coordinate_frame=coordinate_frame,
            structure_name=f"foldforge_assembly_{result.assembly_id or '1'}",
            force=force,
        )
    except StructureError as exc:
        _exit_structure_error(str(exc))

    payload = result.model_dump(mode="json", exclude_none=True)
    if report_out is not None:
        try:
            write_json(
                payload,
                report_out,
                force=force,
                sort_keys=True,
                error_label="could not write assembly expansion report",
            )
        except ExportError as exc:
            _exit_export_error(str(exc))
        console.print(f"OK: wrote assembly expansion report to {report_out}.")

    console.print(f"OK: wrote biological assembly to {output_path}.")
    console.print(
        f"Assembly {result.assembly_id or '?'}: "
        f"{result.atom_count} atoms, {result.chain_count} chains, "
        f"{result.operator_count} operator(s)."
    )
    for warning in result.warnings:
        console.print(f"warning: {warning}")
    if json_output:
        console.print(json.dumps(payload, indent=2, sort_keys=True))


def _print_symmetry_report_summary(report: Any) -> None:
    console.print(f"Structure: {report.source_path}")
    console.print(f"Format: {report.format}")
    console.print(
        f"Models: {report.model_count}  Chains: {report.chain_count}  Atoms: {report.atom_count}"
    )
    if report.coordinate_frame.unit_cell:
        cell = report.coordinate_frame.unit_cell
        console.print(
            "Unit cell: "
            f"a={cell.get('a', 0.0):.3f} b={cell.get('b', 0.0):.3f} "
            f"c={cell.get('c', 0.0):.3f} alpha={cell.get('alpha', 0.0):.2f} "
            f"beta={cell.get('beta', 0.0):.2f} gamma={cell.get('gamma', 0.0):.2f}"
        )
    if report.coordinate_frame.space_group:
        console.print(f"Space group: {report.coordinate_frame.space_group}")
    console.print("Chains:")
    for chain in report.chains:
        console.print(
            f"  {chain.model_id}/{chain.chain_id}: "
            f"{chain.residue_count} residues, {chain.atom_count} atoms"
        )
    console.print("Symmetry contexts:")
    for context in report.symmetry_contexts:
        label = str(context.mode)
        if context.assembly_id:
            label += f" {context.assembly_id}"
        console.print(f"  {label}: {len(context.operators)} operator(s) - {context.description}")
        for warning in context.warnings:
            console.print(f"    warning: {warning}")
    for warning in report.warnings:
        console.print(f"warning: {warning}")


def _exit_structure_error(message: str) -> NoReturn:
    err_console.print(f"structure error: {message}")
    raise typer.Exit(2)


def _exit_export_error(message: str) -> NoReturn:
    err_console.print(f"export error: {message}")
    raise typer.Exit(2)
