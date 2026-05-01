"""Typed registries used by FoldForge modules."""

from __future__ import annotations

import builtins
from dataclasses import dataclass, field

import typer

from foldfoundry.models import NonEmptyStr, StrictModel
from foldfoundry.modules.errors import DuplicateModuleNameError


class CliCommandGroup(StrictModel):
    """A Typer command group contributed by a module."""

    name: NonEmptyStr
    help: str | None = None


class WorkflowDefinition(StrictModel):
    """A workflow capability contributed by a module."""

    name: NonEmptyStr
    module_name: NonEmptyStr
    display_name: NonEmptyStr
    description: NonEmptyStr


class ArtifactDefinition(StrictModel):
    """An artifact type contributed by a module."""

    name: NonEmptyStr
    module_name: NonEmptyStr
    display_name: NonEmptyStr
    description: NonEmptyStr


class ReportDefinition(StrictModel):
    """A report type contributed by a module."""

    name: NonEmptyStr
    module_name: NonEmptyStr
    display_name: NonEmptyStr
    description: NonEmptyStr


@dataclass(slots=True)
class CliRegistry:
    """Register module-owned Typer command groups on the root CLI app."""

    root_app: typer.Typer
    _groups: dict[str, CliCommandGroup] = field(default_factory=dict)

    def add_command_group(
        self,
        name: str,
        app: typer.Typer,
        *,
        help: str | None = None,
    ) -> None:
        """Attach a module command group to the root CLI."""
        if name in self._groups:
            raise DuplicateModuleNameError(f"duplicate CLI command group: {name}")
        self.root_app.add_typer(app, name=name, help=help)
        self._groups[name] = CliCommandGroup(name=name, help=help)

    def list(self) -> builtins.list[CliCommandGroup]:
        """Return registered command groups in deterministic order."""
        return [self._groups[name] for name in sorted(self._groups)]

    def names(self) -> set[str]:
        """Return registered command group names."""
        return set(self._groups)


@dataclass(slots=True)
class WorkflowRegistry:
    """Store module workflow definitions."""

    _definitions: dict[str, WorkflowDefinition] = field(default_factory=dict)

    def register(self, workflow: WorkflowDefinition) -> None:
        """Register a workflow definition."""
        if workflow.name in self._definitions:
            raise DuplicateModuleNameError(f"duplicate workflow definition: {workflow.name}")
        self._definitions[workflow.name] = workflow

    def get(self, name: str) -> WorkflowDefinition:
        """Return a workflow definition by name."""
        return self._definitions[name]

    def list(self) -> builtins.list[WorkflowDefinition]:
        """Return workflow definitions in deterministic order."""
        return [self._definitions[name] for name in sorted(self._definitions)]

    def list_for_module(self, module_name: str) -> builtins.list[WorkflowDefinition]:
        """Return workflow definitions contributed by one module."""
        return [item for item in self.list() if item.module_name == module_name]


@dataclass(slots=True)
class ArtifactRegistry:
    """Store module artifact definitions."""

    _definitions: dict[str, ArtifactDefinition] = field(default_factory=dict)

    def register(self, artifact: ArtifactDefinition) -> None:
        """Register an artifact definition."""
        if artifact.name in self._definitions:
            raise DuplicateModuleNameError(f"duplicate artifact definition: {artifact.name}")
        self._definitions[artifact.name] = artifact

    def get(self, name: str) -> ArtifactDefinition:
        """Return an artifact definition by name."""
        return self._definitions[name]

    def list(self) -> builtins.list[ArtifactDefinition]:
        """Return artifact definitions in deterministic order."""
        return [self._definitions[name] for name in sorted(self._definitions)]

    def list_for_module(self, module_name: str) -> builtins.list[ArtifactDefinition]:
        """Return artifact definitions contributed by one module."""
        return [item for item in self.list() if item.module_name == module_name]


@dataclass(slots=True)
class ReportRegistry:
    """Store module report definitions."""

    _definitions: dict[str, ReportDefinition] = field(default_factory=dict)

    def register(self, report: ReportDefinition) -> None:
        """Register a report definition."""
        if report.name in self._definitions:
            raise DuplicateModuleNameError(f"duplicate report definition: {report.name}")
        self._definitions[report.name] = report

    def get(self, name: str) -> ReportDefinition:
        """Return a report definition by name."""
        return self._definitions[name]

    def list(self) -> builtins.list[ReportDefinition]:
        """Return report definitions in deterministic order."""
        return [self._definitions[name] for name in sorted(self._definitions)]

    def list_for_module(self, module_name: str) -> builtins.list[ReportDefinition]:
        """Return report definitions contributed by one module."""
        return [item for item in self.list() if item.module_name == module_name]
