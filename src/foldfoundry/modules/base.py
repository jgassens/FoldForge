"""Public module-host interfaces for FoldForge modules."""

from collections.abc import Mapping
from dataclasses import dataclass
from logging import Logger
from typing import Any, Protocol

from pydantic import Field

from foldfoundry.models import NonEmptyStr, StrictModel
from foldfoundry.modules.registry import (
    ArtifactRegistry,
    CliRegistry,
    ReportRegistry,
    WorkflowRegistry,
)


class ModuleMetadata(StrictModel):
    """Metadata exposed by a FoldForge module."""

    name: NonEmptyStr
    display_name: NonEmptyStr
    version: NonEmptyStr
    description: NonEmptyStr
    author: str | None = None
    license: str | None = None
    capabilities: list[str] = Field(default_factory=list)
    dependencies: list[str] = Field(default_factory=list)
    optional_dependencies: list[str] = Field(default_factory=list)
    foldforge_min_version: str | None = None
    foldforge_max_version: str | None = None


@dataclass(frozen=True, slots=True)
class ModuleContext:
    """Registration context passed to modules."""

    cli: CliRegistry
    workflows: WorkflowRegistry
    artifacts: ArtifactRegistry
    reports: ReportRegistry
    config: Mapping[str, Any]
    logger: Logger


class FoldForgeModule(Protocol):
    """Protocol implemented by first-party or installed FoldForge modules."""

    metadata: ModuleMetadata

    def register_cli(self, ctx: ModuleContext) -> None:
        """Register Typer command groups."""

    def register_workflows(self, ctx: ModuleContext) -> None:
        """Register workflow definitions."""

    def register_artifacts(self, ctx: ModuleContext) -> None:
        """Register artifact definitions."""

    def register_reports(self, ctx: ModuleContext) -> None:
        """Register report definitions."""
