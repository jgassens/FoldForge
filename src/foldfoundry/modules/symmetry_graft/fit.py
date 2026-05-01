"""Coordinate fitting utilities for grafting modeled atoms into source frames."""

from collections.abc import Sequence

import numpy as np
import numpy.typing as npt

from foldfoundry.errors import GraftError
from foldfoundry.modules.symmetry_graft.graft_models import AnchorFitResult

type CoordinateArray = npt.NDArray[np.float64]
type CoordinateLike = Sequence[float] | npt.NDArray[np.float64]
type CoordinateInput = Sequence[CoordinateLike] | npt.NDArray[np.float64]


def coordinate_array(points: CoordinateInput) -> CoordinateArray:
    """Return validated Nx3 float64 coordinates."""
    coordinates = np.asarray(points, dtype=np.float64)
    if coordinates.ndim != 2 or coordinates.shape[1] != 3:
        raise GraftError("coordinates must have shape Nx3")
    if coordinates.shape[0] == 0:
        raise GraftError("at least one coordinate is required")
    if not np.isfinite(coordinates).all():
        raise GraftError("coordinates must be finite")
    return coordinates


def kabsch_fit(
    mobile_points: CoordinateInput,
    target_points: CoordinateInput,
) -> AnchorFitResult:
    """Fit mobile anchor coordinates onto native target coordinates with Kabsch/SVD."""
    mobile = coordinate_array(mobile_points)
    target = coordinate_array(target_points)
    if mobile.shape != target.shape:
        raise GraftError("mobile and target coordinates must have the same shape")
    if mobile.shape[0] < 3:
        raise GraftError("at least three anchor atoms are required for a rigid 3D fit")

    mobile_centroid = mobile.mean(axis=0)
    target_centroid = target.mean(axis=0)
    mobile_centered = mobile - mobile_centroid
    target_centered = target - target_centroid
    covariance = mobile_centered.T @ target_centered
    u_matrix, _singular_values, vt_matrix = np.linalg.svd(covariance)
    rotation = vt_matrix.T @ u_matrix.T

    if float(np.linalg.det(rotation)) < 0.0:
        vt_matrix[-1, :] *= -1.0
        rotation = vt_matrix.T @ u_matrix.T

    translation = target_centroid - mobile_centroid @ rotation.T
    fitted = mobile @ rotation.T + translation
    anchor_rmsd = rmsd(fitted, target)
    return AnchorFitResult(
        rotation=rotation.tolist(),
        translation=translation.tolist(),
        anchor_rmsd=anchor_rmsd,
        anchor_count=int(mobile.shape[0]),
    )


def apply_transform(
    points: CoordinateInput,
    transform: AnchorFitResult,
) -> CoordinateArray:
    """Apply a row-vector rigid transform to Nx3 coordinates."""
    coordinates = coordinate_array(points)
    rotation = coordinate_array(transform.rotation)
    translation = np.asarray(transform.translation, dtype=np.float64)
    if translation.shape != (3,):
        raise GraftError("transform translation must be a 3-vector")
    transformed = coordinates @ rotation.T + translation
    return transformed


def rmsd(
    observed_points: CoordinateInput,
    expected_points: CoordinateInput,
) -> float:
    """Return root-mean-square distance between paired coordinates."""
    observed = coordinate_array(observed_points)
    expected = coordinate_array(expected_points)
    if observed.shape != expected.shape:
        raise GraftError("RMSD coordinates must have the same shape")
    squared_distances = np.sum((observed - expected) ** 2, axis=1)
    return float(np.sqrt(np.mean(squared_distances)))
