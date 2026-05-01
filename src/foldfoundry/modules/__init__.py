"""FoldForge module-host public API."""

from foldfoundry.modules.base import FoldForgeModule, ModuleContext, ModuleMetadata
from foldfoundry.modules.discovery import (
    BUILTIN_MODULES,
    ENTRY_POINT_GROUP,
    LoadedModule,
    load_builtin_modules,
    load_modules,
)
from foldfoundry.modules.registry import (
    ArtifactDefinition,
    ArtifactRegistry,
    CliCommandGroup,
    CliRegistry,
    ReportDefinition,
    ReportRegistry,
    WorkflowDefinition,
    WorkflowRegistry,
)

__all__ = [
    "BUILTIN_MODULES",
    "ENTRY_POINT_GROUP",
    "ArtifactDefinition",
    "ArtifactRegistry",
    "CliCommandGroup",
    "CliRegistry",
    "FoldForgeModule",
    "LoadedModule",
    "ModuleContext",
    "ModuleMetadata",
    "ReportDefinition",
    "ReportRegistry",
    "WorkflowDefinition",
    "WorkflowRegistry",
    "load_builtin_modules",
    "load_modules",
]
