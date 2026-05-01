"""Tests for FoldForge module discovery."""

from logging import getLogger

import pytest
import typer
from typer.testing import CliRunner

from foldfoundry.modules.base import ModuleContext, ModuleMetadata
from foldfoundry.modules.discovery import load_builtin_modules, load_modules
from foldfoundry.modules.registry import (
    ArtifactDefinition,
    ArtifactRegistry,
    CliRegistry,
    ReportDefinition,
    ReportRegistry,
    WorkflowDefinition,
    WorkflowRegistry,
)


def test_builtin_module_discovery_loads_example_hello() -> None:
    app = typer.Typer()
    ctx = _module_context(app)

    loaded = load_builtin_modules(ctx)
    by_name = {module.name: module for module in loaded}

    assert by_name["example_hello"].status == "loaded"
    assert by_name["example_hello"].cli_groups == ["hello-module"]
    assert ctx.workflows.list_for_module("example_hello")[0].name == "example_hello.ping"
    assert ctx.artifacts.list_for_module("example_hello")[0].name == ("example_hello.ping_artifact")
    assert ctx.reports.list_for_module("example_hello")[0].name == ("example_hello.ping_report")


def test_builtin_module_discovery_loads_symmetry_graft() -> None:
    app = typer.Typer()
    ctx = _module_context(app)

    loaded = load_builtin_modules(ctx)
    by_name = {module.name: module for module in loaded}

    assert by_name["symmetry_graft"].status == "loaded"
    assert by_name["symmetry_graft"].cli_groups == ["graft", "symmetry"]
    assert ctx.workflows.list_for_module("symmetry_graft")[0].name == ("symmetry_preserving_graft")
    assert ctx.artifacts.get("engineered_asu_cif").module_name == "symmetry_graft"
    assert ctx.reports.get("symmetry_report_json").module_name == "symmetry_graft"


def test_builtin_module_cli_group_is_registered() -> None:
    app = typer.Typer()
    ctx = _module_context(app)
    load_builtin_modules(ctx)

    result = CliRunner().invoke(app, ["hello-module", "ping"])

    assert result.exit_code == 0
    assert "example_hello pong" in result.output


def test_entry_point_discovery_loads_fake_module(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = typer.Typer()
    ctx = _module_context(app)

    class FakeEntryPoint:
        name = "fake_entry"

        def load(self) -> object:
            return _FakeEntryPointModule()

    def fake_entry_points(*, group: str) -> list[FakeEntryPoint]:
        assert group == "foldforge.modules"
        return [FakeEntryPoint()]

    monkeypatch.setattr(
        "foldfoundry.modules.discovery.importlib.metadata.entry_points",
        fake_entry_points,
    )

    loaded = load_modules(ctx, builtin_refs=(), include_entry_points=True)

    assert [(module.name, module.status, module.source) for module in loaded] == [
        ("fake_entry", "loaded", "entry_point")
    ]
    assert ctx.workflows.list_for_module("fake_entry")[0].name == "fake_entry.workflow"


def test_failed_entry_point_is_reported_without_breaking_discovery(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = typer.Typer()
    ctx = _module_context(app)

    class FailingEntryPoint:
        name = "broken_plugin"

        def load(self) -> object:
            raise RuntimeError("boom")

    def fake_entry_points(*, group: str) -> list[FailingEntryPoint]:
        assert group == "foldforge.modules"
        return [FailingEntryPoint()]

    monkeypatch.setattr(
        "foldfoundry.modules.discovery.importlib.metadata.entry_points",
        fake_entry_points,
    )

    loaded = load_modules(ctx, builtin_refs=(), include_entry_points=True)

    assert len(loaded) == 1
    assert loaded[0].name == "broken_plugin"
    assert loaded[0].status == "failed"
    assert loaded[0].source == "entry_point"
    assert loaded[0].error is not None
    assert "boom" in loaded[0].error


def test_duplicate_module_names_fail_deterministically() -> None:
    app = typer.Typer()
    ctx = _module_context(app)

    loaded = load_modules(
        ctx,
        builtin_refs=(
            "foldfoundry.modules.example_hello.plugin:module",
            "foldfoundry.modules.example_hello.plugin:module",
        ),
        include_entry_points=False,
    )

    assert [(module.name, module.status) for module in loaded] == [
        ("example_hello", "loaded"),
        ("example_hello", "failed"),
    ]
    assert loaded[1].error is not None
    assert "duplicate module name: example_hello" in loaded[1].error


class _FakeEntryPointModule:
    metadata = ModuleMetadata(
        name="fake_entry",
        display_name="Fake Entry",
        version="0.1.0",
        description="A fake installed module.",
        capabilities=["workflow", "artifact", "report"],
    )

    def register_cli(self, ctx: ModuleContext) -> None:
        return None

    def register_workflows(self, ctx: ModuleContext) -> None:
        ctx.workflows.register(
            WorkflowDefinition(
                name="fake_entry.workflow",
                module_name="fake_entry",
                display_name="Fake Workflow",
                description="A fake workflow.",
            )
        )

    def register_artifacts(self, ctx: ModuleContext) -> None:
        ctx.artifacts.register(
            ArtifactDefinition(
                name="fake_entry.artifact",
                module_name="fake_entry",
                display_name="Fake Artifact",
                description="A fake artifact.",
            )
        )

    def register_reports(self, ctx: ModuleContext) -> None:
        ctx.reports.register(
            ReportDefinition(
                name="fake_entry.report",
                module_name="fake_entry",
                display_name="Fake Report",
                description="A fake report.",
            )
        )


def _module_context(app: typer.Typer) -> ModuleContext:
    return ModuleContext(
        cli=CliRegistry(app),
        workflows=WorkflowRegistry(),
        artifacts=ArtifactRegistry(),
        reports=ReportRegistry(),
        config={},
        logger=getLogger("tests.foldfoundry.modules"),
    )
