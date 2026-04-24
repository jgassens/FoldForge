"""Tests for checked-in example FoldSpec files."""

from pathlib import Path

import pytest

from foldfoundry.io.yaml_io import load_fold_spec

EXAMPLES = Path(__file__).parents[1] / "examples"


@pytest.mark.parametrize("example", sorted(EXAMPLES.glob("*.yaml")))
def test_example_foldspec_validates(example: Path) -> None:
    """Keep README-visible example jobs valid as FoldSpecs."""
    load_fold_spec(example)
