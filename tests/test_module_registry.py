"""Tests for the FoldForge module registries."""

import pytest
import typer
from typer.testing import CliRunner

from foldfoundry.modules.errors import DuplicateModuleNameError
from foldfoundry.modules.registry import (
    ArtifactDefinition,
    ArtifactRegistry,
    CliRegistry,
    ReportDefinition,
    ReportRegistry,
    WorkflowDefinition,
    WorkflowRegistry,
)


def test_cli_registry_registers_typer_command_group() -> None:
    app = typer.Typer()
    module_app = typer.Typer()

    @module_app.command("ping")
    def ping_command() -> None:
        typer.echo("pong")

    registry = CliRegistry(app)
    registry.add_command_group("hello-module", module_app, help="Example module.")

    result = CliRunner().invoke(app, ["hello-module", "ping"])

    assert result.exit_code == 0
    assert "pong" in result.output
    assert [group.name for group in registry.list()] == ["hello-module"]


def test_cli_registry_rejects_duplicate_command_groups() -> None:
    app = typer.Typer()
    registry = CliRegistry(app)
    registry.add_command_group("hello-module", typer.Typer())

    with pytest.raises(DuplicateModuleNameError, match="duplicate CLI command group"):
        registry.add_command_group("hello-module", typer.Typer())


def test_workflow_registry_rejects_duplicate_definitions() -> None:
    registry = WorkflowRegistry()
    definition = WorkflowDefinition(
        name="example.workflow",
        module_name="example",
        display_name="Example Workflow",
        description="A fake workflow.",
    )
    registry.register(definition)

    with pytest.raises(DuplicateModuleNameError, match="duplicate workflow definition"):
        registry.register(definition)


def test_artifact_and_report_registries_are_typed_and_module_scoped() -> None:
    artifacts = ArtifactRegistry()
    reports = ReportRegistry()
    artifact = ArtifactDefinition(
        name="example.artifact",
        module_name="example",
        display_name="Example Artifact",
        description="A fake artifact.",
    )
    report = ReportDefinition(
        name="example.report",
        module_name="example",
        display_name="Example Report",
        description="A fake report.",
    )

    artifacts.register(artifact)
    reports.register(report)

    assert artifacts.get("example.artifact") == artifact
    assert reports.get("example.report") == report
    assert artifacts.list_for_module("example") == [artifact]
    assert reports.list_for_module("example") == [report]
