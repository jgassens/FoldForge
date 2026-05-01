"""CLI inspection commands for the FoldForge module host."""

import logging
from collections.abc import Iterable
from dataclasses import dataclass
from typing import NoReturn

import typer
from rich.console import Console
from rich.table import Table

from foldfoundry.modules import (
    ArtifactRegistry,
    CliRegistry,
    LoadedModule,
    ModuleContext,
    ReportRegistry,
    WorkflowRegistry,
    load_modules,
)


@dataclass(frozen=True, slots=True)
class ModuleHostState:
    """Loaded module state shared by module inspection commands."""

    context: ModuleContext
    loaded_modules: list[LoadedModule]


def create_module_host(root_app: typer.Typer) -> ModuleHostState:
    """Load FoldForge modules and register their CLI command groups."""
    context = ModuleContext(
        cli=CliRegistry(root_app),
        workflows=WorkflowRegistry(),
        artifacts=ArtifactRegistry(),
        reports=ReportRegistry(),
        config={},
        logger=logging.getLogger("foldfoundry.modules"),
    )
    return ModuleHostState(context=context, loaded_modules=load_modules(context))


def build_modules_app(state: ModuleHostState) -> typer.Typer:
    """Build the core `foldforge modules` inspection command group."""
    modules_app = typer.Typer(help="Inspect FoldForge modules.")
    console = Console(soft_wrap=True)

    @modules_app.command("list")
    def modules_list_command() -> None:
        """List discovered FoldForge modules."""
        table = Table("Name", "Version", "Source", "Status", "CLI")
        for loaded in sorted(state.loaded_modules, key=lambda item: item.name):
            table.add_row(
                loaded.name,
                loaded.version or "-",
                loaded.source,
                loaded.status,
                ", ".join(loaded.cli_groups) or "-",
            )
        console.print(table)

    @modules_app.command("info")
    def modules_info_command(module_name: str) -> None:
        """Show metadata and registrations for one FoldForge module."""
        loaded = _find_loaded_module(state.loaded_modules, module_name)
        if loaded is None:
            _fail(f"unknown module: {module_name}")

        console.print(f"[bold]{loaded.name}[/bold]")
        if loaded.display_name:
            console.print(f"Display name: {loaded.display_name}")
        if loaded.description:
            console.print(f"Description: {loaded.description}")
        console.print(f"Status: {loaded.status}")
        console.print(f"Source: {loaded.source}")
        console.print(f"Version: {loaded.version or '-'}")
        if loaded.error:
            console.print(f"Error: {loaded.error}")
        for warning in loaded.warnings:
            console.print(f"Warning: {warning}")

        workflows = state.context.workflows.list_for_module(loaded.name)
        artifacts = state.context.artifacts.list_for_module(loaded.name)
        reports = state.context.reports.list_for_module(loaded.name)

        console.print(f"Capabilities: {_format_names(loaded.capabilities)}")
        console.print(f"Dependencies: {_format_names(loaded.dependencies)}")
        console.print(f"Optional dependencies: {_format_names(loaded.optional_dependencies)}")
        console.print(f"CLI groups: {_format_names(loaded.cli_groups)}")
        console.print(f"Workflows: {_format_names(item.name for item in workflows)}")
        console.print(f"Artifacts: {_format_names(item.name for item in artifacts)}")
        console.print(f"Reports: {_format_names(item.name for item in reports)}")

    return modules_app


def _find_loaded_module(loaded_modules: list[LoadedModule], name: str) -> LoadedModule | None:
    for loaded in loaded_modules:
        if loaded.name == name:
            return loaded
    return None


def _format_names(names: Iterable[object]) -> str:
    items = list(names)
    return ", ".join(str(item) for item in items) or "-"


def _fail(message: str) -> NoReturn:
    typer.echo(message, err=True)
    raise typer.Exit(1)
