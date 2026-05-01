"""Module discovery and failure-safe loading for FoldForge."""

from __future__ import annotations

import importlib
import importlib.metadata
from collections.abc import Iterable, Sequence
from typing import Any, Literal, cast

from pydantic import Field, ValidationError

from foldfoundry import __version__
from foldfoundry.models import NonEmptyStr, StrictModel
from foldfoundry.modules.base import FoldForgeModule, ModuleContext, ModuleMetadata
from foldfoundry.modules.errors import (
    DuplicateModuleNameError,
    InvalidModuleMetadataError,
    ModuleLoadError,
)

ENTRY_POINT_GROUP = "foldforge.modules"
BUILTIN_MODULES: tuple[str, ...] = (
    "foldfoundry.modules.example_hello.plugin:module",
    "foldfoundry.modules.symmetry_graft.plugin:module",
)

ModuleStatus = Literal["loaded", "disabled", "failed"]
ModuleSource = Literal["builtin", "entry_point", "local_path"]


class LoadedModule(StrictModel):
    """Status record for one discovered module."""

    name: NonEmptyStr
    status: ModuleStatus
    source: ModuleSource
    version: str | None = None
    display_name: str | None = None
    description: str | None = None
    error: str | None = None
    warnings: list[str] = Field(default_factory=list)
    capabilities: list[str] = Field(default_factory=list)
    dependencies: list[str] = Field(default_factory=list)
    optional_dependencies: list[str] = Field(default_factory=list)
    cli_groups: list[str] = Field(default_factory=list)


def load_modules(
    ctx: ModuleContext,
    *,
    builtin_refs: Sequence[str] = BUILTIN_MODULES,
    include_entry_points: bool = True,
) -> list[LoadedModule]:
    """Load built-in and installed modules into a registration context."""
    loaded: list[LoadedModule] = []
    seen_names: set[str] = set()

    for ref in builtin_refs:
        loaded.append(_load_object_ref(ref, source="builtin", ctx=ctx, seen_names=seen_names))

    if include_entry_points:
        for entry_point in _iter_entry_points():
            loaded.append(_load_entry_point(entry_point, ctx=ctx, seen_names=seen_names))

    return loaded


def load_builtin_modules(
    ctx: ModuleContext,
    *,
    builtin_refs: Sequence[str] = BUILTIN_MODULES,
) -> list[LoadedModule]:
    """Load built-in modules only."""
    return load_modules(ctx, builtin_refs=builtin_refs, include_entry_points=False)


def _iter_entry_points() -> Iterable[importlib.metadata.EntryPoint]:
    return importlib.metadata.entry_points(group=ENTRY_POINT_GROUP)


def _load_object_ref(
    ref: str,
    *,
    source: ModuleSource,
    ctx: ModuleContext,
    seen_names: set[str],
) -> LoadedModule:
    try:
        module = _module_from_object_ref(ref)
        return _register_module(module, source=source, ctx=ctx, seen_names=seen_names)
    except DuplicateModuleNameError as exc:
        return _failed_module(name=exc.name or _name_from_ref(ref), source=source, error=str(exc))
    except ModuleLoadError as exc:
        return _failed_module(name=_name_from_ref(ref), source=source, error=str(exc))
    except Exception as exc:
        return _failed_module(name=_name_from_ref(ref), source=source, error=str(exc))


def _load_entry_point(
    entry_point: importlib.metadata.EntryPoint,
    *,
    ctx: ModuleContext,
    seen_names: set[str],
) -> LoadedModule:
    try:
        module = cast(FoldForgeModule, entry_point.load())
        return _register_module(module, source="entry_point", ctx=ctx, seen_names=seen_names)
    except DuplicateModuleNameError as exc:
        return _failed_module(
            name=exc.name or entry_point.name, source="entry_point", error=str(exc)
        )
    except ModuleLoadError as exc:
        return _failed_module(name=entry_point.name, source="entry_point", error=str(exc))
    except Exception as exc:
        return _failed_module(name=entry_point.name, source="entry_point", error=str(exc))


def _module_from_object_ref(ref: str) -> FoldForgeModule:
    module_path, separator, object_path = ref.partition(":")
    if not separator or not module_path or not object_path:
        raise ModuleLoadError(f"invalid module object reference: {ref}")

    imported = importlib.import_module(module_path)
    value: Any = imported
    for part in object_path.split("."):
        value = getattr(value, part)
    return cast(FoldForgeModule, value)


def _register_module(
    module: FoldForgeModule,
    *,
    source: ModuleSource,
    ctx: ModuleContext,
    seen_names: set[str],
) -> LoadedModule:
    metadata = _validate_metadata(module)
    if metadata.name in seen_names:
        raise DuplicateModuleNameError(
            f"duplicate module name: {metadata.name}", name=metadata.name
        )

    warnings = _version_warnings(metadata)
    cli_groups_before = ctx.cli.names()
    module.register_workflows(ctx)
    module.register_artifacts(ctx)
    module.register_reports(ctx)
    module.register_cli(ctx)
    cli_groups_after = ctx.cli.names()
    seen_names.add(metadata.name)
    return LoadedModule(
        name=metadata.name,
        status="loaded",
        source=source,
        version=metadata.version,
        display_name=metadata.display_name,
        description=metadata.description,
        warnings=warnings,
        capabilities=metadata.capabilities,
        dependencies=metadata.dependencies,
        optional_dependencies=metadata.optional_dependencies,
        cli_groups=sorted(cli_groups_after - cli_groups_before),
    )


def _validate_metadata(module: FoldForgeModule) -> ModuleMetadata:
    metadata = getattr(module, "metadata", None)
    if metadata is None:
        raise InvalidModuleMetadataError("module does not expose metadata")
    if isinstance(metadata, ModuleMetadata):
        return metadata
    try:
        return ModuleMetadata.model_validate(metadata)
    except ValidationError as exc:
        raise InvalidModuleMetadataError(str(exc)) from exc


def _version_warnings(metadata: ModuleMetadata) -> list[str]:
    warnings: list[str] = []
    if metadata.foldforge_min_version is not None:
        warnings.append(
            "declares foldforge_min_version="
            f"{metadata.foldforge_min_version}; host {__version__} records compatibility only"
        )
    if metadata.foldforge_max_version is not None:
        warnings.append(
            "declares foldforge_max_version="
            f"{metadata.foldforge_max_version}; host {__version__} records compatibility only"
        )
    return warnings


def _failed_module(name: str, *, source: ModuleSource, error: str) -> LoadedModule:
    return LoadedModule(name=name or "unknown", status="failed", source=source, error=error)


def _name_from_ref(ref: str) -> str:
    object_ref = ref.rsplit(":", maxsplit=1)[-1]
    return object_ref.rsplit(".", maxsplit=1)[-1] or ref
