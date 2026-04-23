"""YAML loading helpers."""

from pathlib import Path
from typing import Any, cast

import yaml
from yaml import YAMLError

from foldfoundry.errors import YamlLoadError
from foldfoundry.models import FoldSpec


def load_yaml(path: Path) -> dict[str, Any]:
    """Load a YAML document as a mapping."""
    try:
        with path.open(encoding="utf-8") as handle:
            loaded = yaml.safe_load(handle)
    except FileNotFoundError as exc:
        raise YamlLoadError(f"{path}: file not found") from exc
    except OSError as exc:
        raise YamlLoadError(f"{path}: could not read file: {exc}") from exc
    except YAMLError as exc:
        raise YamlLoadError(f"{path}: invalid YAML: {exc}") from exc

    if not isinstance(loaded, dict):
        raise YamlLoadError(f"{path}: YAML document must be a mapping")
    return cast(dict[str, Any], loaded)


def load_fold_spec(path: Path) -> FoldSpec:
    """Load and validate a FoldSpec from YAML."""
    return FoldSpec.model_validate(load_yaml(path))
