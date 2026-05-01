"""JSON file writing helpers."""

import json
from pathlib import Path
from typing import Any

from foldfoundry.errors import ExportError


def write_json(
    payload: Any,
    output_path: Path,
    *,
    force: bool = False,
    sort_keys: bool = False,
    directory_message: str = "--out must be a file path, not a directory",
    error_label: str = "could not write JSON",
) -> None:
    """Write indented JSON with consistent overwrite and directory checks."""
    if output_path.exists() and output_path.is_dir():
        raise ExportError(f"{output_path}: {directory_message}")
    if output_path.exists() and not force:
        raise ExportError(f"{output_path}: file exists; pass --force to overwrite")

    try:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(
            json.dumps(payload, indent=2, sort_keys=sort_keys) + "\n",
            encoding="utf-8",
        )
    except OSError as exc:
        raise ExportError(f"{output_path}: {error_label}: {exc}") from exc
