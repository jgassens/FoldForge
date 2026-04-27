"""FoldSpec document loading and writing helpers."""

import json
from pathlib import Path
from typing import Any

from foldfoundry.errors import ExportError, YamlLoadError
from foldfoundry.io.yaml_io import load_yaml
from foldfoundry.models import FoldSpec


def load_fold_spec_document(path: Path) -> FoldSpec:
    """Load a FoldSpec from JSON or YAML based on the file suffix."""
    if path.suffix.lower() == ".json":
        return load_fold_spec_json(path)
    return FoldSpec.model_validate(load_yaml(path))


def load_fold_spec_json(path: Path) -> FoldSpec:
    """Load and validate a FoldSpec JSON document."""
    try:
        loaded: Any = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise YamlLoadError(f"{path}: file not found") from exc
    except json.JSONDecodeError as exc:
        raise YamlLoadError(f"{path}: invalid JSON: {exc}") from exc
    except OSError as exc:
        raise YamlLoadError(f"{path}: could not read file: {exc}") from exc
    if not isinstance(loaded, dict):
        raise YamlLoadError(f"{path}: JSON document must be an object")
    return FoldSpec.model_validate(loaded)


def write_fold_spec_json(spec: FoldSpec, output_path: Path, *, force: bool = False) -> None:
    """Write a FoldSpec JSON document."""
    if output_path.exists() and output_path.is_dir():
        raise ExportError(f"{output_path}: --out must be a file path, not a directory")
    if output_path.exists() and not force:
        raise ExportError(f"{output_path}: file exists; pass --force to overwrite")

    try:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(
            json.dumps(spec.model_dump(mode="json", exclude_none=True), indent=2) + "\n",
            encoding="utf-8",
        )
    except OSError as exc:
        raise ExportError(f"{output_path}: could not write FoldSpec: {exc}") from exc
