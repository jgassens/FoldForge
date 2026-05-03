"""Opt-in live smoke tests for user-supplied real RCSB structures."""

from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import urlretrieve

import pytest

from foldfoundry.modules.symmetry_graft import inspect_structure

pytestmark = pytest.mark.live

RCSB_REAL_STRUCTURE_SMOKE_CASES = (
    ("7LGE", False),
    ("1QBE", True),
    ("4V4M", True),
    ("5UU5", False),
)


@pytest.mark.parametrize(("pdb_id", "expect_crystal_metadata"), RCSB_REAL_STRUCTURE_SMOKE_CASES)
def test_live_rcsb_structure_inspection_uses_crystal_metadata_or_fallback(
    tmp_path: Path,
    pdb_id: str,
    expect_crystal_metadata: bool,
) -> None:
    """Download a real RCSB mmCIF and verify crystal metadata or fallback behavior."""
    structure_path = tmp_path / f"{pdb_id}.cif"
    _download_rcsb_mmcif(pdb_id, structure_path)

    report = inspect_structure(structure_path)
    crystal_contexts = [
        context for context in report.symmetry_contexts if context.mode == "crystal_packing"
    ]

    assert report.format == "mmcif"
    assert report.atom_count > 0
    assert any(context.mode == "deposited" for context in report.symmetry_contexts)
    if expect_crystal_metadata:
        assert report.coordinate_frame.unit_cell
        assert report.coordinate_frame.space_group
        assert crystal_contexts
        assert crystal_contexts[0].unit_cell
        assert crystal_contexts[0].space_group
    else:
        assert not crystal_contexts


def _download_rcsb_mmcif(pdb_id: str, output_path: Path) -> None:
    url = f"https://files.rcsb.org/download/{pdb_id}.cif"
    try:
        urlretrieve(url, output_path)
    except (HTTPError, URLError, TimeoutError) as exc:
        pytest.fail(f"RCSB live structure download failed for {pdb_id}: {exc}")
