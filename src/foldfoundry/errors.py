"""Error types and formatting helpers for FoldFoundry."""

from collections.abc import Iterable
from typing import Any

from pydantic import ValidationError


class FoldFoundryError(Exception):
    """Base exception for expected FoldFoundry failures."""


class YamlLoadError(FoldFoundryError):
    """Raised when a YAML document cannot be loaded as a FoldSpec."""


class ExportError(FoldFoundryError):
    """Raised when an export cannot be written."""


class BrowserLaunchError(FoldFoundryError):
    """Raised when a user-operated browser session cannot be launched."""


class BrowserAutomationError(FoldFoundryError):
    """Raised when browser automation after manual login fails."""


class ResultParseError(FoldFoundryError):
    """Raised when backend results cannot be parsed."""


class StructureError(FoldFoundryError):
    """Raised when a structure file or its metadata cannot be inspected."""


class GraftError(FoldFoundryError):
    """Raised when a source-frame graft cannot be prepared or applied."""


_UNION_LABELS = {"protein", "dna", "rna", "ligand"}


def format_validation_errors(error: ValidationError) -> list[str]:
    """Return single-line validation errors with YAML-style locations."""
    messages: list[str] = []
    for item in error.errors():
        location = format_location(item.get("loc", ()))
        message = str(item.get("msg", "validation error")).replace("\n", " ")
        messages.append(f"{location}: {message}")
    return messages


def format_location(location: Iterable[Any]) -> str:
    """Format a Pydantic error location as a YAML-style path."""
    path = ""
    for part in location:
        if isinstance(part, str) and part in _UNION_LABELS:
            continue
        if isinstance(part, int):
            path += f"[{part}]"
            continue
        if path:
            path += "."
        path += str(part)
    return path or "job"
