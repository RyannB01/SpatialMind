"""COLMAP reconstruction worker for uploaded room scans."""
from __future__ import annotations

import json
import math
import os
import shutil
import struct
import subprocess
from pathlib import Path
from typing import Callable, TypedDict

import cv2
import numpy as np
import trimesh
from scipy.spatial import cKDTree

Progress = Callable[[int, str], None]


class SparseComponentDiagnostics(TypedDict):
    """Facts emitted by COLMAP for one connected sparse component."""

    component: str
    registered_views: int
    sparse_points: int


class CaptureEvidence(TypedDict):
    """Observed camera-tracking evidence used to gate room-level analysis.

    These are COLMAP facts rather than estimates.  A successful GLB can still
    represent only a small, disconnected part of a room, so the API keeps the
    viewer available while withholding measurements, floor plans, and reports
    until the tracked camera coverage is adequate.
    """

    selected_component: str
    frame_count: int
    registered_views: int
    registration_ratio: float
    sparse_points: int
    components: list[SparseComponentDiagnostics]
    analysis_recommended: bool
    guidance: str


class EstimatedEnvelope(TypedDict):
    """A conservative visual estimate fitted only to observed COLMAP points."""

    kind: str
    center: list[float]
    size: list[float]
    observed_point_count: int
    source: str
    disclaimer: str


class CaptureMotionDiagnostics(TypedDict):
    """Lightweight evidence that selected views contain a real viewpoint change."""

    compared_pairs: int
    low_motion_pairs: int
    low_motion_fraction: float
    median_frame_difference: float
    median_feature_motion_px: float | None
    stationary: bool


class SpatialFrame(TypedDict):
    """Relative coordinate frame derived from COLMAP camera positions."""

    applied: bool
    source: str
    camera_centers: int
    camera_path_span: float
    observed_span: float
    parallax_ratio: float
    disclaimer: str


class FrameSelection(TypedDict):
    """One sharp frame retained from the uploaded video."""

    timestamp: float
    path: Path
    source_path: Path
    source_features: int
    tracking_features: int
    clarified: bool


# A phone walkthrough contains hundreds or thousands of video frames, but the
# reconstruction should work from a small set of well-spread camera views.  The
# limits below are deliberately conservative for the project's RTX 2050 GPU.
# Most 30-60 second room loops need only the lower bound. Longer recordings
# require more bridge views for adjacent frames to keep enough visual overlap
# for camera tracking, but the ceilings remain well below an unbounded video.
QUICK_MIN_FRAME_BUDGET = 18
QUICK_MAX_FRAME_BUDGET = 28
DETAILED_MIN_FRAME_BUDGET = 24
DETAILED_MAX_FRAME_BUDGET = 42
QUICK_TARGET_VIEW_SPACING_S = 2.5
DETAILED_TARGET_VIEW_SPACING_S = 2.0
# Laplacian scores vary substantially with phone resolution, compression, and
# indoor lighting.  We keep a modest floor and select the sharpest frame within
# each time window, instead of rejecting compressed-but-usable phone footage.
MIN_SHARP_FRAME_SCORE = 12.0
# Uniform time sampling can skip a fast turn from one textured area to another.
# Retain a small, bounded set of midpoint frames only where adjacent selected
# views have weak geometric overlap.  This gives COLMAP a bridge without
# turning every phone video into an unbounded photo set.
BRIDGE_MATCH_MAX_EDGE = 480
BRIDGE_MIN_GEOMETRIC_INLIERS = 24
BRIDGE_MIN_INTERVAL_S = 1.0
MAX_BRIDGE_VIEWS_PER_SCAN = 4
# The frame clarification pass is deliberately lightweight: it works before
# COLMAP, uses no generative model, and never fills missing pixels or invents
# a surface. These ORB counts are only a registration-readiness signal; final
# camera registration remains COLMAP's responsibility.
FRAME_TRACKING_MAX_EDGE = 640
FRAME_TRACKING_FEATURES = 1_200
# Twelve observed points are the minimum needed to export a valid sparse GLB.
# They do not make a room model trustworthy; downstream code must label such a
# result as low detail.  This guard only rejects empty or malformed geometry,
# not real camera-tracking evidence that dense depth could not improve.
MIN_SPARSE_POINT_CLOUD_POINTS = 12
MIN_DENSE_POINT_CLOUD_POINTS = 2_000
MAX_VIEWER_POINT_CLOUD_POINTS = 120_000
# A room-level analysis needs more than a non-empty point cloud.  These
# conservative coverage requirements intentionally keep the known 21/35-view
# (60%) and 10/20-view (50%) partial captures in preview-only mode.
MIN_ANALYSIS_REGISTERED_VIEWS = 16
MIN_ANALYSIS_REGISTRATION_RATIO = 0.70
MIN_ANALYSIS_SPARSE_POINTS = 1_000
# A partial scan can still have enough observed tracking for a coarse coverage
# envelope. This is intentionally a lower bar than room analysis and never
# produces walls, verified dimensions, or a floor plan.
MIN_ESTIMATE_REGISTERED_VIEWS = 12
MIN_ESTIMATE_SPARSE_POINTS = 1_000
# A video can contain strong image motion while the phone only rotates in one
# place. Camera centres from the sparse model expose that lack of parallax.
# The ratio is scale-independent because both values are in COLMAP units.
MIN_CAMERA_CENTERS_FOR_SPATIAL_FRAME = 6
MIN_CAMERA_PARALLAX_RATIO = 0.01
# Dense depth can include a small number of isolated points. Keep the actual
# reconstruction but remove only statistically distant floaters before export.
DENSE_OUTLIER_NEIGHBOURS = 8
DENSE_OUTLIER_MAD_MULTIPLIER = 3.0
# Poisson meshing can stretch a plausible-looking surface across an occlusion.
# Keep only mesh faces whose vertices remain close to the multi-view dense
# points that actually support them; this is refinement, not hole filling.
MESH_SUPPORT_NEIGHBOUR_PERCENTILE = 95.0
MESH_SUPPORT_DISTANCE_MULTIPLIER = 2.5
MIN_MESH_COMPONENT_FACES = 50
# Before starting COLMAP, reject recordings that hold a nearly identical view
# for most of the capture. Photogrammetry needs parallax; a long shot of one
# door, bed, or wall cannot be turned into a truthful room model. These values
# are intentionally conservative so a normal slow room loop is not rejected.
MOTION_ANALYSIS_MAX_EDGE = 320
STATIONARY_FRAME_DIFFERENCE_THRESHOLD = 0.10
STATIONARY_FEATURE_MOTION_PX_THRESHOLD = 6.0
STATIONARY_LOW_MOTION_FRACTION = 0.70
MIN_MOTION_COMPARISONS = 8


class ReconstructionError(RuntimeError):
    pass


def _run(command: list[str], *, root: Path, label: str) -> None:
    env = os.environ.copy()
    # The CUDA build is preferred when present; the no-CUDA build remains a
    # portable fallback for machines without an NVIDIA GPU.
    colmap_root = root / "tools" / ("colmap-cuda" if (root / "tools" / "colmap-cuda" / "COLMAP.bat").exists() else "colmap")
    env["PATH"] = f"{colmap_root / 'bin'};{env.get('PATH', '')}"
    env["QT_PLUGIN_PATH"] = str(colmap_root / "plugins")
    # Windows batch launchers need an explicit cmd host when invoked from a worker
    # process; this also preserves COLMAP's DLL and Qt plugin environment.
    process = subprocess.run(["cmd.exe", "/d", "/c", *command], cwd=root, env=env, capture_output=True, text=True)
    if process.returncode:
        detail = (process.stderr or process.stdout or "COLMAP returned an unknown error")[-2000:]
        raise ReconstructionError(f"{label} failed: {detail}")


def _read_colmap_count(path: Path, label: str) -> int:
    """Read the item count stored at the start of a COLMAP binary model file.

    ``images.bin`` contains the number of registered images and ``points3D.bin``
    contains the number of sparse 3D points. Reading the small header avoids an
    extra model conversion just to choose the most complete disconnected model.
    """
    try:
        with path.open("rb") as stream:
            header = stream.read(8)
    except OSError as error:
        raise ReconstructionError(f"Could not inspect COLMAP {label} data: {error}") from error
    if len(header) != 8:
        raise ReconstructionError(f"COLMAP {label} data is incomplete: {path.name}")
    return int(struct.unpack("<Q", header)[0])


def _select_primary_sparse_model(models: list[Path]) -> tuple[Path, list[SparseComponentDiagnostics]]:
    """Choose the connected model with the broadest registered camera coverage.

    COLMAP numbers disconnected components by creation order, not by quality.
    A small two-image component may therefore be ``0`` while the useful room
    component is ``1`` or later. Registered views are the strongest coverage
    signal; sparse-point count provides a deterministic tie-breaker.
    """
    components: list[tuple[Path, SparseComponentDiagnostics]] = []
    for model in models:
        diagnostics: SparseComponentDiagnostics = {
            "component": model.name,
            "registered_views": _read_colmap_count(model / "images.bin", "registered-view"),
            "sparse_points": _read_colmap_count(model / "points3D.bin", "sparse-point"),
        }
        components.append((model, diagnostics))
    if not components:
        raise ReconstructionError("COLMAP did not produce a readable sparse model.")
    selected_model, _ = max(
        components,
        key=lambda item: (
            item[1]["registered_views"],
            item[1]["sparse_points"],
            item[1]["component"],
        ),
    )
    return selected_model, [diagnostics for _, diagnostics in components]


def _qvec_to_rotation_matrix(qvec: np.ndarray) -> np.ndarray:
    """Convert COLMAP's world-to-camera quaternion into a rotation matrix."""
    norm = float(np.linalg.norm(qvec))
    if norm <= 1e-12:
        raise ReconstructionError("COLMAP returned an invalid camera orientation.")
    qw, qx, qy, qz = qvec / norm
    return np.array([
        [1 - 2 * (qy * qy + qz * qz), 2 * (qx * qy - qz * qw), 2 * (qx * qz + qy * qw)],
        [2 * (qx * qy + qz * qw), 1 - 2 * (qx * qx + qz * qz), 2 * (qy * qz - qx * qw)],
        [2 * (qx * qz - qy * qw), 2 * (qy * qz + qx * qw), 1 - 2 * (qx * qx + qy * qy)],
    ])


def _read_camera_centers(images_path: Path) -> np.ndarray:
    """Read registered camera centres from COLMAP's binary sparse model."""
    try:
        with images_path.open("rb") as stream:
            header = stream.read(8)
            if len(header) != 8:
                raise ReconstructionError("COLMAP camera data is incomplete.")
            image_count = int(struct.unpack("<Q", header)[0])
            centres: list[np.ndarray] = []
            for _ in range(image_count):
                record = stream.read(64)
                if len(record) != 64:
                    raise ReconstructionError("COLMAP camera data ended unexpectedly.")
                _, qw, qx, qy, qz, tx, ty, tz, _ = struct.unpack("<IdddddddI", record)
                while True:
                    character = stream.read(1)
                    if not character:
                        raise ReconstructionError("COLMAP camera image name is incomplete.")
                    if character == b"\x00":
                        break
                point_count_data = stream.read(8)
                if len(point_count_data) != 8:
                    raise ReconstructionError("COLMAP camera observations are incomplete.")
                point_count = int(struct.unpack("<Q", point_count_data)[0])
                stream.seek(point_count * 24, 1)
                rotation = _qvec_to_rotation_matrix(np.array([qw, qx, qy, qz], dtype=float))
                translation = np.array([tx, ty, tz], dtype=float)
                centres.append(-rotation.T @ translation)
    except OSError as error:
        raise ReconstructionError(f"Could not inspect COLMAP camera positions: {error}") from error
    return np.asarray(centres, dtype=float)


def _read_camera_up_vectors(images_path: Path) -> np.ndarray:
    """Image Y points down in COLMAP. Image-up resolves the path normal's sign."""
    up=[]
    with images_path.open("rb") as stream:
        count=struct.unpack("<Q",stream.read(8))[0]
        for _ in range(count):
            row=struct.unpack("<IdddddddI",stream.read(64))
            while True:
                char=stream.read(1)
                if not char:
                    raise ReconstructionError("Truncated camera orientation data")
                if char==b"\0":
                    break
            observations=struct.unpack("<Q",stream.read(8))[0]
            stream.seek(observations*24,1)
            up.append(-_qvec_to_rotation_matrix(np.asarray(row[1:5]))[1])
    return np.asarray(up)


def _read_registered_image_names(images_path: Path) -> set[str]:
    """Return the selected image files that COLMAP actually registered."""
    try:
        with images_path.open("rb") as stream:
            header = stream.read(8)
            if len(header) != 8:
                raise ReconstructionError("COLMAP camera data is incomplete.")
            names: set[str] = set()
            for _ in range(int(struct.unpack("<Q", header)[0])):
                record = stream.read(64)
                if len(record) != 64:
                    raise ReconstructionError("COLMAP camera data ended unexpectedly.")
                name_bytes = bytearray()
                while True:
                    character = stream.read(1)
                    if not character:
                        raise ReconstructionError("COLMAP camera image name is incomplete.")
                    if character == b"\x00":
                        break
                    name_bytes.extend(character)
                point_count_data = stream.read(8)
                if len(point_count_data) != 8:
                    raise ReconstructionError("COLMAP camera observations are incomplete.")
                point_count = int(struct.unpack("<Q", point_count_data)[0])
                stream.seek(point_count * 24, 1)
                names.add(name_bytes.decode("utf-8", errors="replace"))
    except OSError as error:
        raise ReconstructionError(f"Could not inspect COLMAP registered frames: {error}") from error
    return names


def _write_frame_registration_manifest(images_path: Path, selected_model: Path, output_dir: Path) -> dict[str, int]:
    """Join frame-preparation diagnostics with COLMAP's final registration facts."""
    preparation_path = images_path / "frame-preparation.json"
    preparation: dict[str, object] = {}
    try:
        parsed = json.loads(preparation_path.read_text(encoding="utf-8"))
        preparation = parsed if isinstance(parsed, dict) else {}
        frames = preparation.get("frames", [])
    except (OSError, json.JSONDecodeError):
        frames = []
    if not isinstance(frames, list):
        frames = []
    frames = [frame for frame in frames if isinstance(frame, dict)]
    registered_names = _read_registered_image_names(selected_model / "images.bin")
    registered_count = 0
    for frame in frames:
        registered = str(frame.get("file", "")) in registered_names
        frame["registered_by_colmap"] = registered
        registered_count += int(registered)
    payload = {
        "method": preparation.get("method", "frame preparation unavailable"),
        "registered_frames": registered_count,
        "selected_frames": len(frames),
        "frames": frames,
    }
    (output_dir / "frame-registration.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return {"selected_frames": len(frames), "registered_frames": registered_count}


def _robust_span(points: np.ndarray, lower_percentile: float = 5.0, upper_percentile: float = 95.0) -> float:
    """Return a stable diagonal span without letting isolated points dominate."""
    finite = points[np.isfinite(points).all(axis=1)] if points.ndim == 2 else np.empty((0, 3))
    if len(finite) < 2:
        return 0.0
    lower, upper = np.percentile(finite, [lower_percentile, upper_percentile], axis=0)
    return float(np.linalg.norm(upper - lower))


def _spatial_frame_from_camera_path(
    camera_centres: np.ndarray,
    cloud: trimesh.points.PointCloud,
    camera_up: np.ndarray | None = None,
) -> tuple[SpatialFrame, np.ndarray | None]:
    """Create a relative Y-up frame from the observed camera path.

    COLMAP coordinates have no fixed up axis. A room walk-through normally has
    a mostly horizontal camera path, so the least-varying path direction gives
    a reliable relative up vector. The transform is only applied when the path
    contains enough two-dimensional movement; otherwise the raw reconstruction
    is preserved and the viewer makes no floor-grid claim.
    """
    vertices = np.asarray(cloud.vertices, dtype=float)
    vertices = vertices[np.isfinite(vertices).all(axis=1)]
    centres = camera_centres[np.isfinite(camera_centres).all(axis=1)] if camera_centres.ndim == 2 else np.empty((0, 3))
    observed_span = _robust_span(vertices, 2.0, 98.0)
    camera_span = _robust_span(centres)
    parallax_ratio = camera_span / observed_span if observed_span > 1e-9 else 0.0
    frame: SpatialFrame = {
        "applied": False,
        "source": "raw COLMAP coordinates",
        "camera_centers": int(len(centres)),
        "camera_path_span": round(camera_span, 5),
        "observed_span": round(observed_span, 5),
        "parallax_ratio": round(parallax_ratio, 5),
        "disclaimer": "No reliable horizontal grid could be derived from this camera path.",
    }
    if len(centres) < MIN_CAMERA_CENTERS_FOR_SPATIAL_FRAME or len(vertices) < 3:
        return frame, None

    origin = np.median(centres, axis=0)
    path = centres - origin
    covariance = path.T @ path / len(path)
    eigenvalues, eigenvectors = np.linalg.eigh(covariance)
    if eigenvalues[-1] <= 1e-12 or eigenvalues[1] / eigenvalues[-1] < 0.01:
        return frame, None

    right = eigenvectors[:, -1]
    up = eigenvectors[:, 0]
    forward = np.cross(right, up)
    forward_norm = float(np.linalg.norm(forward))
    if forward_norm <= 1e-9:
        return frame, None
    forward /= forward_norm
    basis = np.column_stack((right, up, forward))
    local_vertices = (vertices - origin) @ basis
    lower_y, upper_y = np.percentile(local_vertices[:, 1], [2.0, 98.0])
    # A phone is normally closer to the floor than the ceiling. Use that fact
    # only to choose which of the two mathematically equivalent up directions
    # should be positive; it does not estimate a physical floor height.
    upright=None
    if camera_up is not None and len(camera_up):
        upright=np.median(camera_up,axis=0)
        length=np.linalg.norm(upright)
        upright=upright/length if length>.5 else None
    flip=(basis[:,1]@upright<0) if upright is not None else abs(lower_y)>abs(upper_y)
    if flip:
        basis[:, 1] *= -1
        basis[:, 2] *= -1
        local_vertices = (vertices - origin) @ basis

    offset = np.array([
        np.median(local_vertices[:, 0]),
        np.percentile(local_vertices[:, 1], 2.0),
        np.median(local_vertices[:, 2]),
    ])
    transform = np.eye(4)
    transform[:3, :3] = basis.T
    transform[:3, 3] = -(basis.T @ origin) - offset
    frame.update({
        "applied": True,
        "source_to_world": transform.tolist(),
        "source": "relative horizontal frame from the COLMAP camera path",
        "disclaimer": "The grid is aligned from relative camera movement; it is not a scaled floor plan.",
    })
    if upright is not None:
        frame["upright_source"]="median registered camera image-up; resolves vertical sign, not measured gravity"
        frame["camera_up_alignment"]=float(basis[:,1]@upright)
    return frame, transform


def _transform_point_cloud(cloud: trimesh.points.PointCloud, transform: np.ndarray | None) -> trimesh.points.PointCloud:
    """Copy a cloud into the viewer frame without changing its observed points."""
    vertices = np.asarray(cloud.vertices, dtype=float)
    if transform is not None:
        vertices = trimesh.transform_points(vertices, transform)
    colors = cloud.colors.copy() if cloud.colors is not None and len(cloud.colors) else None
    return trimesh.points.PointCloud(vertices=vertices, colors=colors)


def _remove_dense_outliers(cloud: trimesh.points.PointCloud) -> trimesh.points.PointCloud:
    """Remove only isolated dense-depth floaters while retaining observed clusters."""
    vertices = np.asarray(cloud.vertices, dtype=float)
    finite = np.isfinite(vertices).all(axis=1)
    if not finite.all():
        vertices = vertices[finite]
        colors = cloud.colors[finite] if cloud.colors is not None and len(cloud.colors) else None
        cloud = trimesh.points.PointCloud(vertices=vertices, colors=colors)
    if len(vertices) < max(MIN_DENSE_POINT_CLOUD_POINTS, DENSE_OUTLIER_NEIGHBOURS + 1):
        return cloud

    distances, _ = cKDTree(vertices).query(vertices, k=DENSE_OUTLIER_NEIGHBOURS)
    neighbour_distance = np.median(distances[:, 1:], axis=1)
    median = float(np.median(neighbour_distance))
    median_absolute_deviation = float(np.median(np.abs(neighbour_distance - median)))
    threshold = median + max(
        DENSE_OUTLIER_MAD_MULTIPLIER * 1.4826 * median_absolute_deviation,
        median * 2.5,
    )
    keep = neighbour_distance <= threshold
    if int(keep.sum()) < MIN_DENSE_POINT_CLOUD_POINTS or keep.all():
        return cloud
    colors = cloud.colors[keep] if cloud.colors is not None and len(cloud.colors) else None
    return trimesh.points.PointCloud(vertices=vertices[keep], colors=colors)


def _trim_mesh_to_observed_support(
    mesh: trimesh.Trimesh,
    cloud: trimesh.points.PointCloud,
) -> trimesh.Trimesh:
    """Remove Poisson faces that are not backed by nearby observed depth points.

    Poisson reconstructs a smooth surface from incomplete data and can bridge
    across a doorway, furniture gap, or unseen corner. The radius is derived
    from the scan's own local point spacing, so it adapts to the arbitrary
    COLMAP scale and does not infer a new room boundary.
    """
    if len(mesh.vertices) < 3 or len(mesh.faces) < 3 or len(cloud.vertices) < 3:
        return mesh
    point_tree = cKDTree(np.asarray(cloud.vertices))
    neighbour_distances, _ = point_tree.query(np.asarray(cloud.vertices), k=2)
    spacing = float(np.percentile(neighbour_distances[:, 1], MESH_SUPPORT_NEIGHBOUR_PERCENTILE))
    if not math.isfinite(spacing) or spacing <= 0:
        return mesh
    support_radius = spacing * MESH_SUPPORT_DISTANCE_MULTIPLIER
    vertex_distances, _ = point_tree.query(np.asarray(mesh.vertices), k=1)
    supported_vertices = vertex_distances <= support_radius
    supported_faces = supported_vertices[np.asarray(mesh.faces)].all(axis=1)
    if int(supported_faces.sum()) < MIN_MESH_COMPONENT_FACES:
        return mesh

    refined = mesh.copy()
    refined.update_faces(supported_faces)
    refined.remove_unreferenced_vertices()
    components = [
        component
        for component in refined.split(only_watertight=False)
        if len(component.faces) >= MIN_MESH_COMPONENT_FACES
    ]
    if not components:
        return mesh
    return trimesh.util.concatenate(components)


def _build_capture_evidence(
    *,
    frame_count: int,
    selected_component: SparseComponentDiagnostics,
    sparse_components: list[SparseComponentDiagnostics],
) -> CaptureEvidence:
    """Turn COLMAP's verified tracking results into an honest readiness gate."""
    registered_views = selected_component["registered_views"]
    sparse_points = selected_component["sparse_points"]
    registration_ratio = round(registered_views / frame_count, 2) if frame_count else 0.0
    analysis_recommended = (
        registered_views >= MIN_ANALYSIS_REGISTERED_VIEWS
        and registration_ratio >= MIN_ANALYSIS_REGISTRATION_RATIO
        and sparse_points >= MIN_ANALYSIS_SPARSE_POINTS
    )
    if analysis_recommended:
        guidance = "Camera coverage is sufficient for provisional room analysis; derived measurements remain estimates."
    elif registered_views < MIN_ANALYSIS_REGISTERED_VIEWS:
        guidance = (
            f"Only {registered_views} of {frame_count} selected views registered. "
            "Keep this as a 3D preview and record one continuous room loop with overlapping views."
        )
    elif registration_ratio < MIN_ANALYSIS_REGISTRATION_RATIO:
        guidance = (
            f"Only {registered_views} of {frame_count} selected views registered ({registration_ratio:.0%}). "
            "Keep this as a 3D preview and revisit each wall with overlapping views."
        )
    else:
        guidance = (
            f"Only {sparse_points} verified 3D points were tracked. "
            "Keep this as a 3D preview and include more textured surfaces in even lighting."
        )
    return {
        "selected_component": selected_component["component"],
        "frame_count": frame_count,
        "registered_views": registered_views,
        "registration_ratio": registration_ratio,
        "sparse_points": sparse_points,
        "components": sparse_components,
        "analysis_recommended": analysis_recommended,
        "guidance": guidance,
    }


def _estimate_observed_coverage_envelope(
    cloud: trimesh.points.PointCloud,
    evidence: CaptureEvidence,
) -> EstimatedEnvelope | None:
    """Fit a robust visual envelope to observed geometry from a partial scan.

    This is deliberately not a synthetic mesh or an estimated room size. It
    trims only the extreme two-percent outliers from verified COLMAP points,
    then offers the resulting axis-aligned volume as an optional viewer aid.
    The coordinates remain in COLMAP reconstruction units and are never used
    by scene analysis, reports, or floor plans.
    """
    if (
        evidence["registered_views"] < MIN_ESTIMATE_REGISTERED_VIEWS
        or evidence["sparse_points"] < MIN_ESTIMATE_SPARSE_POINTS
    ):
        return None

    vertices = np.asarray(cloud.vertices, dtype=float)
    vertices = vertices[np.isfinite(vertices).all(axis=1)]
    if len(vertices) < MIN_ESTIMATE_SPARSE_POINTS:
        return None

    lower, upper = np.percentile(vertices, [2.0, 98.0], axis=0)
    size = upper - lower
    if not np.isfinite(size).all() or np.any(size <= 1e-6):
        return None

    center = (lower + upper) / 2.0
    return {
        "kind": "observed-coverage-envelope",
        "center": [round(float(value), 7) for value in center],
        "size": [round(float(value), 7) for value in size],
        "observed_point_count": int(len(vertices)),
        "source": "robust bounds of observed COLMAP points",
        "disclaimer": (
            "Optional coverage estimate only. It is not scanned walls or a verified room measurement."
        ),
    }


def _resize_longest_edge(frame: cv2.typing.MatLike, max_size: int) -> cv2.typing.MatLike:
    """Downscale without changing aspect ratio or unexpectedly enlarging a frame."""
    height, width = frame.shape[:2]
    longest_edge = max(width, height)
    if longest_edge <= max_size:
        return frame
    scale = max_size / longest_edge
    return cv2.resize(
        frame,
        (max(1, round(width * scale)), max(1, round(height * scale))),
        interpolation=cv2.INTER_AREA,
    )


def _sharpness(frame: cv2.typing.MatLike) -> float:
    return float(cv2.Laplacian(cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY), cv2.CV_64F).var())


def _tracking_feature_count(frame: cv2.typing.MatLike) -> int:
    """Return a cheap, repeatable indication of frame trackability.

    COLMAP's SIFT extraction is the final authority. ORB is used here only to
    compare a source frame with its clarified alternative before the expensive
    reconstruction begins.
    """
    preview = _resize_longest_edge(frame, FRAME_TRACKING_MAX_EDGE)
    grayscale = cv2.cvtColor(preview, cv2.COLOR_BGR2GRAY)
    detector = cv2.ORB_create(nfeatures=FRAME_TRACKING_FEATURES, fastThreshold=10)
    keypoints = detector.detect(grayscale, None)
    return len(keypoints)


def _clarify_frame_for_tracking(frame: cv2.typing.MatLike) -> tuple[cv2.typing.MatLike, int, int, bool]:
    """Make one selected video frame easier to match without changing its geometry.

    The operation is limited to local luminance contrast and a gentle unsharp
    mask. It never synthesises pixels, removes objects, or warps the image.
    If the source has at least as many trackable features, it is retained.
    """
    source_features = _tracking_feature_count(frame)
    lab = cv2.cvtColor(frame, cv2.COLOR_BGR2LAB)
    lightness, channel_a, channel_b = cv2.split(lab)
    clarified_lightness = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8)).apply(lightness)
    # This modest unsharp mask helps compressed phone edges without trying to
    # deblur motion blur, which no deterministic image operation can recover.
    softened = cv2.GaussianBlur(clarified_lightness, (0, 0), 0.8)
    clarified_lightness = cv2.addWeighted(clarified_lightness, 1.12, softened, -0.12, 0)
    clarified = cv2.cvtColor(cv2.merge((clarified_lightness, channel_a, channel_b)), cv2.COLOR_LAB2BGR)
    clarified_features = _tracking_feature_count(clarified)
    if clarified_features >= source_features:
        return clarified, source_features, clarified_features, True
    return frame, source_features, source_features, False


def _write_frame_preparation_manifest(images_path: Path, selected: list[FrameSelection]) -> None:
    """Persist per-frame clarity facts for diagnostics after a scan completes."""
    payload = {
        "method": "local CLAHE luminance contrast plus gentle unsharp masking; source retained when it tracks better",
        "frames": [
            {
                "file": frame["path"].name,
                "source_file": frame["source_path"].name,
                "timestamp_s": round(frame["timestamp"], 3),
                "source_features": frame["source_features"],
                "tracking_features": frame["tracking_features"],
                "clarified": frame["clarified"],
            }
            for frame in selected
        ],
    }
    (images_path / "frame-preparation.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")


def _bridge_overlap_inliers(first_path: Path, second_path: Path) -> int:
    """Return a small, robust overlap score for two selected camera views.

    This is deliberately cheaper than COLMAP's SIFT matching. It is only used
    to decide whether a midpoint frame could preserve a visual bridge in the
    uploaded video; COLMAP remains responsible for final camera geometry.
    """
    first = cv2.imread(str(first_path), cv2.IMREAD_GRAYSCALE)
    second = cv2.imread(str(second_path), cv2.IMREAD_GRAYSCALE)
    if first is None or second is None:
        return 0
    first = _resize_longest_edge(first, BRIDGE_MATCH_MAX_EDGE)
    second = _resize_longest_edge(second, BRIDGE_MATCH_MAX_EDGE)
    detector = cv2.ORB_create(nfeatures=800, fastThreshold=12)
    first_keypoints, first_descriptors = detector.detectAndCompute(first, None)
    second_keypoints, second_descriptors = detector.detectAndCompute(second, None)
    if first_descriptors is None or second_descriptors is None:
        return 0
    matches = cv2.BFMatcher(cv2.NORM_HAMMING).knnMatch(first_descriptors, second_descriptors, k=2)
    good_matches = [
        pair[0]
        for pair in matches
        if len(pair) == 2 and pair[0].distance < 0.75 * pair[1].distance
    ]
    if len(good_matches) < 8:
        return 0
    first_points = np.float32([first_keypoints[match.queryIdx].pt for match in good_matches])
    second_points = np.float32([second_keypoints[match.trainIdx].pt for match in good_matches])
    _, inlier_mask = cv2.findFundamentalMat(first_points, second_points, cv2.FM_RANSAC, 1.5, 0.995)
    return int(inlier_mask.sum()) if inlier_mask is not None else 0


def _bridge_midpoints(selected: list[FrameSelection], available_slots: int) -> list[float]:
    """Choose midpoint timestamps for weakly connected selected view pairs."""
    if available_slots <= 0:
        return []
    candidates: list[tuple[int, float]] = []
    for first, second in zip(selected, selected[1:]):
        interval = second["timestamp"] - first["timestamp"]
        if interval < BRIDGE_MIN_INTERVAL_S:
            continue
        inliers = _bridge_overlap_inliers(first["path"], second["path"])
        if inliers < BRIDGE_MIN_GEOMETRIC_INLIERS:
            candidates.append((inliers, first["timestamp"] + interval / 2.0))
    return [timestamp for _, timestamp in sorted(candidates)[:available_slots]]


def _extract_sharp_targets(
    video_path: Path,
    target_times: list[float],
    target_window_s: float,
    max_size: int,
    images_path: Path,
    source_images_path: Path,
    prefix: str,
) -> list[FrameSelection]:
    """Select the sharpest usable video frame around each requested timestamp."""
    if not target_times:
        return []
    capture = cv2.VideoCapture(str(video_path))
    if not capture.isOpened():
        raise ReconstructionError("The uploaded video could not be decoded.")
    fps = float(capture.get(cv2.CAP_PROP_FPS))
    selected: list[FrameSelection] = []
    target_index = 0
    read_count = 0
    best_frame: cv2.typing.MatLike | None = None
    best_timestamp = 0.0
    best_score = -1.0

    def save_best() -> None:
        nonlocal best_frame, best_score
        if best_frame is not None and best_score >= MIN_SHARP_FRAME_SCORE:
            path = images_path / f"_{prefix}_{len(selected) + 1:04d}.jpg"
            source_path = source_images_path / f"_{prefix}_{len(selected) + 1:04d}.jpg"
            frame = _resize_longest_edge(best_frame, max_size)
            prepared, source_features, tracking_features, clarified = _clarify_frame_for_tracking(frame)
            cv2.imwrite(str(path), prepared, [cv2.IMWRITE_JPEG_QUALITY, 92])
            # Camera registration benefits from clarification, while dense
            # colour and surface estimation need the original phone colour.
            # Both paths share the exact filename and dimensions.
            cv2.imwrite(str(source_path), frame, [cv2.IMWRITE_JPEG_QUALITY, 95])
            selected.append(
                {
                    "timestamp": best_timestamp,
                    "path": path,
                    "source_path": source_path,
                    "source_features": source_features,
                    "tracking_features": tracking_features,
                    "clarified": clarified,
                }
            )
        best_frame = None
        best_score = -1.0

    while target_index < len(target_times):
        ok, frame = capture.read()
        if not ok:
            break
        read_count += 1
        time_ms = capture.get(cv2.CAP_PROP_POS_MSEC)
        timestamp = time_ms / 1000.0 if time_ms > 0 else read_count / max(fps, 30.0)
        while target_index < len(target_times) and timestamp > target_times[target_index] + target_window_s:
            save_best()
            target_index += 1
        if target_index >= len(target_times):
            break
        if timestamp >= target_times[target_index] - target_window_s:
            score = _sharpness(frame)
            if score > best_score:
                best_frame = frame.copy()
                best_timestamp = timestamp
                best_score = score
    if target_index < len(target_times):
        save_best()
    capture.release()
    return selected


def _motion_frame(image_path: Path, target_size: tuple[int, int] | None = None) -> cv2.typing.MatLike | None:
    """Load one selected view at a small, consistent resolution for preflight."""
    frame = cv2.imread(str(image_path), cv2.IMREAD_GRAYSCALE)
    if frame is None:
        return None
    frame = _resize_longest_edge(frame, MOTION_ANALYSIS_MAX_EDGE)
    if target_size is not None and (frame.shape[1], frame.shape[0]) != target_size:
        frame = cv2.resize(frame, target_size, interpolation=cv2.INTER_AREA)
    return frame


def _capture_motion_diagnostics(images_path: Path) -> CaptureMotionDiagnostics:
    """Measure viewpoint change across the selected frames before running COLMAP.

    Pixel difference catches a camera held on the same view. ORB feature
    displacement distinguishes that case from a normal, textured room loop.
    This is only an early rejection guard: COLMAP remains the authority for
    actual camera tracking and 3D geometry.
    """
    image_paths = sorted(images_path.glob("frame_*.jpg"))
    frames: list[cv2.typing.MatLike] = []
    target_size: tuple[int, int] | None = None
    for image_path in image_paths:
        frame = _motion_frame(image_path, target_size)
        if frame is None:
            continue
        if target_size is None:
            target_size = (frame.shape[1], frame.shape[0])
        frames.append(frame)

    differences = [
        float(np.mean(cv2.absdiff(first, second)) / 255.0)
        for first, second in zip(frames, frames[1:])
    ]
    compared_pairs = len(differences)
    if not differences:
        return {
            "compared_pairs": 0,
            "low_motion_pairs": 0,
            "low_motion_fraction": 0.0,
            "median_frame_difference": 0.0,
            "median_feature_motion_px": None,
            "stationary": False,
        }

    # ORB is available through OpenCV and runs in well under a second at this
    # resolution. It gives a useful second signal when a camera is nearly still
    # but automatic exposure produces small pixel-level changes.
    detector = cv2.ORB_create(nfeatures=600, fastThreshold=15)
    features = [detector.detectAndCompute(frame, None) for frame in frames]
    matcher = cv2.BFMatcher(cv2.NORM_HAMMING)
    feature_motion: list[float] = []
    for (first_keypoints, first_descriptors), (second_keypoints, second_descriptors) in zip(features, features[1:]):
        if first_descriptors is None or second_descriptors is None:
            continue
        matches = matcher.knnMatch(first_descriptors, second_descriptors, k=2)
        good_matches = []
        for pair in matches:
            if len(pair) != 2:
                continue
            first_match, second_match = pair
            if first_match.distance < 0.75 * second_match.distance:
                good_matches.append(first_match)
        if len(good_matches) < 12:
            continue
        distances = [
            math.dist(
                first_keypoints[match.queryIdx].pt,
                second_keypoints[match.trainIdx].pt,
            )
            for match in good_matches
        ]
        feature_motion.append(float(np.median(distances)))

    low_motion_pairs = sum(
        difference < STATIONARY_FRAME_DIFFERENCE_THRESHOLD for difference in differences
    )
    low_motion_fraction = low_motion_pairs / compared_pairs
    median_frame_difference = float(np.median(differences))
    median_feature_motion = float(np.median(feature_motion)) if feature_motion else None
    stationary = (
        compared_pairs >= MIN_MOTION_COMPARISONS
        and low_motion_fraction >= STATIONARY_LOW_MOTION_FRACTION
        and median_frame_difference < STATIONARY_FRAME_DIFFERENCE_THRESHOLD
        and (
            median_feature_motion is None
            or median_feature_motion < STATIONARY_FEATURE_MOTION_PX_THRESHOLD
        )
    )
    return {
        "compared_pairs": compared_pairs,
        "low_motion_pairs": low_motion_pairs,
        "low_motion_fraction": round(low_motion_fraction, 3),
        "median_frame_difference": round(median_frame_difference, 4),
        "median_feature_motion_px": round(median_feature_motion, 2) if median_feature_motion is not None else None,
        "stationary": stationary,
    }


def _require_viewpoint_motion(images_path: Path) -> None:
    """Stop a stationary capture before it spends minutes in COLMAP."""
    diagnostics = _capture_motion_diagnostics(images_path)
    if diagnostics["stationary"]:
        raise ReconstructionError(
            "This video stayed almost still for most selected views, so it cannot form a reliable 3D reconstruction. "
            "A fixed view of one door, bed, or wall does not create depth. Record one slow continuous loop around the room, "
            "moving a little between views and keeping each new view overlapping with the previous one."
        )


def _video_timing(video_path: Path) -> tuple[float, float]:
    """Return usable duration/FPS, including browser WebM files with bad metadata.

    OpenCV commonly reports an impossible frame count and 1000 FPS for
    MediaRecorder WebM uploads.  When that happens, a short timestamp-only
    probe is much cheaper than COLMAP and lets the actual reconstruction sample
    the complete room loop instead of just its opening seconds.
    """
    probe = cv2.VideoCapture(str(video_path))
    if not probe.isOpened():
        raise ReconstructionError("The uploaded video could not be decoded.")
    fps = float(probe.get(cv2.CAP_PROP_FPS))
    frame_total = int(probe.get(cv2.CAP_PROP_FRAME_COUNT))
    reported_duration_s = frame_total / fps if fps > 1 and frame_total > 0 else 0.0
    # A normal phone MP4 has reliable duration metadata. Browser WebM does not.
    if 0.5 <= reported_duration_s <= 600:
        probe.release()
        return reported_duration_s, fps

    last_timestamp_ms = 0.0
    while probe.grab():
        last_timestamp_ms = max(last_timestamp_ms, float(probe.get(cv2.CAP_PROP_POS_MSEC)))
    probe.release()
    return last_timestamp_ms / 1000.0, fps


def _frame_budget_for_duration(duration_s: float, quick: bool) -> int:
    """Keep sequential camera views close enough to retain visual overlap."""
    minimum, maximum, target_spacing = (
        (QUICK_MIN_FRAME_BUDGET, QUICK_MAX_FRAME_BUDGET, QUICK_TARGET_VIEW_SPACING_S)
        if quick
        else (DETAILED_MIN_FRAME_BUDGET, DETAILED_MAX_FRAME_BUDGET, DETAILED_TARGET_VIEW_SPACING_S)
    )
    if not quick:
        maximum = max(minimum, min(120, int(os.getenv("SPATIALMIND_DETAILED_FRAME_LIMIT", str(maximum)))))
        target_spacing = max(.25, min(5., float(os.getenv("SPATIALMIND_DETAILED_VIEW_SPACING_S", str(target_spacing)))))
    if duration_s <= 0:
        return minimum
    return min(maximum, max(minimum, math.ceil(duration_s / target_spacing)))


def extract_frames(
    video_path: Path,
    images_path: Path,
    progress: Progress,
    quick: bool,
    source_images_path: Path | None = None,
) -> int:
    images_path.mkdir(parents=True, exist_ok=True)
    source_images_path = source_images_path or images_path.parent / "source-images"
    source_images_path.mkdir(parents=True, exist_ok=True)
    duration_s, _ = _video_timing(video_path)
    # Select views across the entire video rather than accepting the first N
    # sharp frames. This keeps the ending of a room loop in the reconstruction.
    # A small window around each target lets us choose the sharpest frame at
    # that point in the walk.
    frame_budget = _frame_budget_for_duration(duration_s, quick)
    maximum_budget = QUICK_MAX_FRAME_BUDGET if quick else max(DETAILED_MIN_FRAME_BUDGET, min(120, int(os.getenv("SPATIALMIND_DETAILED_FRAME_LIMIT", str(DETAILED_MAX_FRAME_BUDGET)))))
    max_size = 896 if quick else 1152
    if duration_s > 0:
        target_times = [duration_s * (index + 0.5) / frame_budget for index in range(frame_budget)]
        view_spacing_s = duration_s / frame_budget
        target_window_s = min(0.6, max(0.2, view_spacing_s * 0.45))
    else:
        # Some browser videos do not expose reliable duration metadata. Keep a
        # bounded fallback for those uploads rather than decoding indefinitely.
        target_times = [float(index) for index in range(frame_budget)]
        target_window_s = 0.25

    selected = _extract_sharp_targets(
        video_path,
        target_times,
        target_window_s,
        max_size,
        images_path,
        source_images_path,
        "base",
    )
    if len(selected) < 12:
        raise ReconstructionError(
            "Too few sharp, well-spread frames were found. Record a slow 20-60 second room loop with good light."
        )

    # Detailed scans have spare capacity for bridge frames. Quick Preview is
    # already close to its small all-pairs matching cap, so it only adds a
    # bridge when the original timing budget left room.
    bridge_count = 0
    while len(selected) < maximum_budget and bridge_count < MAX_BRIDGE_VIEWS_PER_SCAN:
        bridge_times = _bridge_midpoints(
            selected,
            min(maximum_budget - len(selected), MAX_BRIDGE_VIEWS_PER_SCAN - bridge_count),
        )
        if not bridge_times:
            break
        bridge_views = _extract_sharp_targets(
            video_path,
            bridge_times,
            target_window_s=min(target_window_s, 0.45),
            max_size=max_size,
            images_path=images_path,
            source_images_path=source_images_path,
            prefix=f"bridge_{bridge_count:02d}",
        )
        if not bridge_views:
            break
        selected.extend(bridge_views)
        bridge_count += len(bridge_views)
    if bridge_count:
        progress(14, f"Added {bridge_count} bridge views at low-overlap turns")

    # COLMAP's sequential matcher relies on filename order. Write the final
    # selected views chronologically after inserting bridge frames.
    for index, frame in enumerate(sorted(selected, key=lambda item: item["timestamp"]), start=1):
        frame["path"].replace(images_path / f"frame_{index:04d}.jpg")
        frame["path"] = images_path / f"frame_{index:04d}.jpg"
        frame["source_path"].replace(source_images_path / f"frame_{index:04d}.jpg")
        frame["source_path"] = source_images_path / f"frame_{index:04d}.jpg"
    _write_frame_preparation_manifest(images_path, sorted(selected, key=lambda item: item["timestamp"]))
    clarified_count = sum(1 for frame in selected if frame["clarified"])
    progress(15, f"Prepared {len(selected)} camera viewpoints; clarified {clarified_count} low-contrast frames")
    return len(selected)


def _export_point_cloud_glb(cloud: trimesh.points.PointCloud, output_path: Path) -> int:
    """Export actual reconstructed points for browsers when no honest mesh exists."""
    vertex_count = len(cloud.vertices)
    stride = max(1, (vertex_count + MAX_VIEWER_POINT_CLOUD_POINTS - 1) // MAX_VIEWER_POINT_CLOUD_POINTS)
    colors = cloud.colors[::stride] if cloud.colors is not None and len(cloud.colors) else None
    viewer_cloud = trimesh.points.PointCloud(cloud.vertices[::stride], colors=colors)
    viewer_cloud.export(output_path)
    return len(viewer_cloud.vertices)


def _export_surface_with_points_glb(
    mesh: trimesh.Trimesh,
    cloud: trimesh.points.PointCloud,
    output_path: Path,
) -> int:
    """Package an observed surface with the dense points that support it.

    Poisson can create a useful partial surface while leaving much of a room's
    fine visual detail in the dense cloud. Keeping both in the GLB makes that
    limitation visible without filling the missing geometry with a synthetic
    room shell.
    """
    stride = max(1, (len(cloud.vertices) + MAX_VIEWER_POINT_CLOUD_POINTS - 1) // MAX_VIEWER_POINT_CLOUD_POINTS)
    colors = cloud.colors[::stride] if cloud.colors is not None and len(cloud.colors) else None
    viewer_cloud = trimesh.points.PointCloud(cloud.vertices[::stride], colors=colors)
    scene = trimesh.Scene()
    scene.add_geometry(mesh, node_name="observed-surfaces")
    scene.add_geometry(viewer_cloud, node_name="observed-dense-points")
    scene.export(output_path)
    return len(viewer_cloud.vertices)


def _write_reconstruction_metadata(
    output_dir: Path,
    *,
    representation: str,
    quality: str,
    geometry_quality: str,
    geometry_source: str,
    matching_strategy: str,
    frame_count: int,
    point_count: int,
    selected_component: SparseComponentDiagnostics,
    sparse_components: list[SparseComponentDiagnostics],
    capture_evidence: CaptureEvidence,
    frame_registration: dict[str, int],
    estimated_envelope: EstimatedEnvelope | None,
    spatial_frame: SpatialFrame,
    mesh_vertices: int = 0,
    mesh_faces: int = 0,
) -> None:
    """Persist facts the API and UI can use to label the rendered asset honestly."""
    metadata: dict[str, object] = {
        "representation": representation,
        "quality": quality,
        "geometry_quality": geometry_quality,
        "geometry_source": geometry_source,
        "matching_strategy": matching_strategy,
        "frame_count": frame_count,
        "point_count": point_count,
        "selected_component": selected_component["component"],
        "registered_views": selected_component["registered_views"],
        "sparse_points": selected_component["sparse_points"],
        "sparse_components": sparse_components,
        "capture_evidence": capture_evidence,
        "frame_registration": frame_registration,
        "spatial_frame": spatial_frame,
        "mesh_vertices": mesh_vertices,
        "mesh_faces": mesh_faces,
    }
    if estimated_envelope is not None:
        metadata["estimated_envelope"] = estimated_envelope
    (output_dir / "reconstruction.json").write_text(
        json.dumps(metadata, indent=2),
        encoding="utf-8",
    )


def reconstruct_scan(scan_id: str, video_path: Path, root: Path, progress: Progress, quality: str = "quick") -> dict[str, object]:
    run_dir = root / "backend" / "runs" / scan_id
    output_dir = root / "backend" / "models" / scan_id
    if run_dir.exists():
        shutil.rmtree(run_dir)
    if output_dir.exists():
        shutil.rmtree(output_dir)
    images = run_dir / "images"
    sparse = run_dir / "sparse"
    dense = run_dir / "dense"
    output_dir.mkdir(parents=True, exist_ok=True)
    quick = quality != "full"
    source_images = run_dir / "source-images"
    frame_count = extract_frames(video_path, images, progress, quick, source_images)
    progress(16, "Checking for enough camera movement between selected views")
    _require_viewpoint_motion(images)

    tool_root = Path(os.getenv("SPATIALMIND_TOOL_ROOT", str(root / "tools")))
    cuda_colmap = tool_root / "colmap-cuda" / "COLMAP.bat"
    use_cuda = cuda_colmap.exists()
    colmap = str(cuda_colmap if use_cuda else tool_root / "colmap" / "COLMAP.bat")
    gpu = "1" if use_cuda else "0"
    database = run_dir / "database.db"
    # The 4 GB RTX 2050 benefits more from consistently completing a dense
    # reconstruction than from a few more high-resolution views that push it
    # into paging. Detailed mode still retains more image detail than Quick.
    image_size = "960" if quick else "1152"
    dense_size = "640" if quick else "768"
    max_features = "4096" if quick else "5200"
    max_matches = "8192" if quick else "12288"
    patch_iterations = "3" if quick else "4"
    poisson_depth = "8" if quick else "9"
    # Fusion must see a point in several depth maps, but COLMAP's default of
    # five discards too much of an indoor scan made with a phone. Quick keeps
    # four-view support for speed and cleanliness. Detailed uses two *real*
    # calibrated depth-map observations, then removes isolated floaters. This
    # retains surfaces that a short room walk sees only twice; it does not
    # estimate or invent unseen walls.
    fusion_min_pixels = "4" if quick else "2"
    progress(18, "Quick GPU feature extraction" if quick and use_cuda else "Finding image features with GPU acceleration" if use_cuda else "Finding image features")
    _run([colmap, "feature_extractor", "--database_path", str(database), "--image_path", str(images), "--ImageReader.single_camera", "1", "--FeatureExtraction.use_gpu", gpu, "--FeatureExtraction.max_image_size", image_size, "--SiftExtraction.max_num_features", max_features], root=root, label="Feature extraction")
    progress(32, "Matching overlapping viewpoints")
    matching_strategy = "quick-exhaustive" if quick else "detailed-sequential"
    if quick:
        # Quick is deliberately capped at 28 views, so all-pairs matching stays
        # bounded while rescuing casual phone videos that contain a pause, turn,
        # or revisit to the same area. This is substantially more reliable than
        # assuming the capture order is one perfectly continuous camera path.
        _run(
            [
                colmap,
                "exhaustive_matcher",
                "--database_path",
                str(database),
                "--FeatureMatching.use_gpu",
                gpu,
                "--FeatureMatching.max_num_matches",
                max_matches,
            ],
            root=root,
            label="Quick all-pairs feature matching",
        )
    else:
        # Detailed scans can include up to 42 bridge views. A 12-view window
        # and COLMAP's verified guided matching bridge gentle turns and room
        # revisits while keeping the five-minute target practical on the
        # project's RTX 2050 GPU.
        _run(
            [
                colmap,
                "sequential_matcher",
                "--database_path",
                str(database),
                "--FeatureMatching.use_gpu",
                gpu,
                "--FeatureMatching.max_num_matches",
                max_matches,
                "--FeatureMatching.guided_matching",
                "1",
                "--SequentialMatching.overlap",
                "12",
                "--SequentialMatching.quadratic_overlap",
                "1",
            ],
            root=root,
            label="Detailed sequential feature matching",
        )
    sparse.mkdir(parents=True, exist_ok=True)
    progress(46, "Estimating camera positions and sparse geometry")
    _run([colmap, "mapper", "--database_path", str(database), "--image_path", str(images), "--output_path", str(sparse)], root=root, label="Sparse reconstruction")
    models = sorted(path for path in sparse.iterdir() if path.is_dir())
    selected_model: Path | None = None
    sparse_components: list[SparseComponentDiagnostics] = []
    selected_component: SparseComponentDiagnostics | None = None
    if models:
        selected_model, sparse_components = _select_primary_sparse_model(models)
        selected_component = next(
            diagnostics for diagnostics in sparse_components if diagnostics["component"] == selected_model.name
        )

    # Sequential matching is the fast path for a continuous detailed walk.
    # If it loses too many views, add the missing non-temporal pairs and map
    # once more. This is bounded by the 42-view detailed cap and is only paid
    # for a weak first pass; it is especially useful when a room loop revisits
    # an early doorway or turns through a visually different corner.
    needs_recovery = (
        not quick
        and (
            selected_component is None
            or selected_component["registered_views"] / frame_count < MIN_ANALYSIS_REGISTRATION_RATIO
        )
    )
    if needs_recovery:
        recovery_sparse = run_dir / "sparse-recovery"
        progress(49, "Recovering weak camera links across the room loop")
        _run(
            [
                colmap,
                "exhaustive_matcher",
                "--database_path",
                str(database),
                "--FeatureMatching.use_gpu",
                gpu,
                "--FeatureMatching.max_num_matches",
                max_matches,
                "--FeatureMatching.guided_matching",
                "1",
            ],
            root=root,
            label="Detailed recovery all-pairs feature matching",
        )
        recovery_sparse.mkdir(parents=True, exist_ok=True)
        _run(
            [colmap, "mapper", "--database_path", str(database), "--image_path", str(images), "--output_path", str(recovery_sparse)],
            root=root,
            label="Recovered sparse reconstruction",
        )
        recovery_models = sorted(path for path in recovery_sparse.iterdir() if path.is_dir())
        if recovery_models:
            recovery_model, recovery_components = _select_primary_sparse_model(recovery_models)
            recovery_component = next(
                diagnostics for diagnostics in recovery_components if diagnostics["component"] == recovery_model.name
            )
            if selected_component is None or recovery_component["registered_views"] > selected_component["registered_views"]:
                selected_model = recovery_model
                sparse_components = recovery_components
                selected_component = recovery_component
                matching_strategy = "detailed-sequential-plus-exhaustive-recovery"
            else:
                matching_strategy = "detailed-sequential; recovery-retained-no-more-views"

    if selected_model is None or selected_component is None:
        raise ReconstructionError("COLMAP could not form a scene. Record slower, include textured surfaces, and keep adjacent views overlapping.")
    frame_registration = _write_frame_registration_manifest(images, selected_model, output_dir)
    capture_evidence = _build_capture_evidence(
        frame_count=frame_count,
        selected_component=selected_component,
        sparse_components=sparse_components,
    )
    sparse_ply = output_dir / "sparse.ply"
    progress(
        62,
        f"Selected COLMAP component {selected_component['component']} with {selected_component['registered_views']} registered views",
    )
    _run([colmap, "model_converter", "--input_path", str(selected_model), "--output_path", str(sparse_ply), "--output_type", "PLY"], root=root, label="Point cloud export")
    cloud = trimesh.load(sparse_ply)
    if not isinstance(cloud, trimesh.points.PointCloud) or len(cloud.vertices) < MIN_SPARSE_POINT_CLOUD_POINTS:
        raise ReconstructionError("The scan did not produce enough 3D points. Include more textured surfaces and move more slowly.")
    camera_centres = _read_camera_centers(selected_model / "images.bin")
    spatial_frame, spatial_transform = _spatial_frame_from_camera_path(camera_centres, cloud, _read_camera_up_vectors(selected_model / "images.bin"))
    if spatial_frame["parallax_ratio"] < MIN_CAMERA_PARALLAX_RATIO:
        raise ReconstructionError(
            "This capture mostly rotated from one spot, so COLMAP could not measure enough camera baseline for room depth. "
            "A 360-degree pan is not a 3D room scan. Walk slowly around the room or take a small step between overlapping views."
        )
    cloud = _transform_point_cloud(cloud, spatial_transform)
    cloud.export(output_dir / "point-cloud.ply")
    representation = "point-cloud"
    point_count = len(cloud.vertices)
    mesh_vertices = 0
    mesh_faces = 0
    geometry_quality = "sparse-preview"
    geometry_source = "sparse-camera-tracking"
    dense_cloud: trimesh.points.PointCloud | None = None
    dense_cloud_source: trimesh.points.PointCloud | None = None
    if use_cuda:
        try:
            progress(66, "Preparing calibrated views for dense depth estimation")
            _run([colmap, "image_undistorter", "--image_path", str(source_images), "--input_path", str(selected_model), "--output_path", str(dense), "--output_type", "COLMAP", "--max_image_size", dense_size], root=root, label="Colour-preserving image undistortion")
            progress(73, "Estimating dense depth maps on the NVIDIA GPU")
            _run([colmap, "patch_match_stereo", "--workspace_path", str(dense), "--workspace_format", "COLMAP", "--PatchMatchStereo.gpu_index", "0", "--PatchMatchStereo.max_image_size", dense_size, "--PatchMatchStereo.num_iterations", patch_iterations, "--PatchMatchStereo.geom_consistency", "true"], root=root, label="Dense depth estimation")
            fused = dense / "fused.ply"
            progress(86, "Fusing depth maps into the room point cloud")
            _run([colmap, "stereo_fusion", "--workspace_path", str(dense), "--workspace_format", "COLMAP", "--output_path", str(fused), "--StereoFusion.min_num_pixels", fusion_min_pixels], root=root, label="Depth-map fusion")
            candidate = trimesh.load(fused)
            if isinstance(candidate, trimesh.points.PointCloud) and len(candidate.vertices) >= MIN_DENSE_POINT_CLOUD_POINTS:
                dense_cloud_source = _remove_dense_outliers(candidate)
                dense_cloud = _transform_point_cloud(dense_cloud_source, spatial_transform)
            else:
                progress(92, "Dense depth was limited; preserving the sparse point-cloud preview")
        except (OSError, ReconstructionError, ValueError):
            # The sparse cloud came directly from verified camera tracking. Keep
            # that observed geometry when optional dense processing cannot run;
            # never replace it with a hull or synthetic room surface.
            progress(92, "Dense depth could not complete; preserving the sparse point-cloud preview")

    if dense_cloud is not None:
        # The dense cloud is a more complete representation than the sparse
        # camera-tracking cloud, so make it the exported point-cloud asset.
        dense_cloud.export(output_dir / "point-cloud.ply")
        point_count = len(dense_cloud.vertices)
        geometry_quality = "dense-point-cloud"
        geometry_source = "dense-depth-fusion"
        mesh_path = output_dir / "mesh.ply"
        progress(93, "Building the room surface mesh")
        mesh = None
        try:
            _run([colmap, "poisson_mesher", "--input_path", str(dense / "fused.ply"), "--output_path", str(mesh_path), "--PoissonMeshing.depth", poisson_depth], root=root, label="Surface meshing")
            candidate = trimesh.load(mesh_path, force="mesh")
            if hasattr(candidate, "vertices") and hasattr(candidate, "faces") and len(candidate.vertices) >= 100 and len(candidate.faces) >= 100:
                mesh = _trim_mesh_to_observed_support(candidate, dense_cloud_source)
        except ReconstructionError:
            # A valid dense point cloud remains a real and useful result even
            # when Poisson cannot close it into a surface. The fallback below
            # is deliberately labelled as points rather than a fabricated mesh.
            mesh = None
        if mesh is not None:
            if dense_cloud_source is not None and dense_cloud_source.colors is not None and len(dense_cloud_source.colors):
                _, nearest = cKDTree(dense_cloud_source.vertices).query(mesh.vertices)
                mesh.visual.vertex_colors = dense_cloud_source.colors[nearest]
            if spatial_transform is not None:
                mesh.apply_transform(spatial_transform)
            mesh.export(mesh_path)
            mesh.export(output_dir / "mesh.obj")
            representation = "surface-mesh"
            mesh_vertices = len(mesh.vertices)
            mesh_faces = len(mesh.faces)
            geometry_quality = "surface-mesh"
            geometry_source = "poisson-meshing"
            progress(96, "Packaging observed surfaces and dense scan detail")
            _export_surface_with_points_glb(mesh, dense_cloud, output_dir / "model.glb")
        else:
            # COLMAP can leave a tiny, invalid mesh file behind even when the
            # loaded result has no usable faces. It is not an exportable room
            # mesh, so keep the output directory faithful to its point-cloud
            # representation.
            mesh_path.unlink(missing_ok=True)
            progress(96, "Packaging the real dense point cloud")
            _export_point_cloud_glb(dense_cloud, output_dir / "model.glb")
    else:
        # A sparse cloud is still observed geometry. A convex hull would invent
        # room surfaces that were never reconstructed, so never use it as a 3D
        # fallback on a machine without a successful dense reconstruction.
        progress(96, "Packaging the reconstructed sparse point-cloud preview")
        _export_point_cloud_glb(cloud, output_dir / "model.glb")
    observed_cloud = dense_cloud if dense_cloud is not None else cloud
    estimated_envelope = _estimate_observed_coverage_envelope(observed_cloud, capture_evidence)
    _write_reconstruction_metadata(
        output_dir,
        representation=representation,
        quality="quick" if quick else "full",
        geometry_quality=geometry_quality,
        geometry_source=geometry_source,
        matching_strategy=matching_strategy,
        frame_count=frame_count,
        point_count=point_count,
        selected_component=selected_component,
        sparse_components=sparse_components,
        capture_evidence=capture_evidence,
        frame_registration=frame_registration,
        estimated_envelope=estimated_envelope,
        spatial_frame=spatial_frame,
        mesh_vertices=mesh_vertices,
        mesh_faces=mesh_faces,
    )
    progress(100, "3D model ready")
    return {
        "model_id": scan_id,
        "frame_count": frame_count,
        "quality": "quick" if quick else "full",
        "representation": representation,
        "geometry_quality": geometry_quality,
        "geometry_source": geometry_source,
        "matching_strategy": matching_strategy,
        "point_count": point_count,
        "selected_component": selected_component["component"],
        "registered_views": selected_component["registered_views"],
        "sparse_points": selected_component["sparse_points"],
        "sparse_components": sparse_components,
        "capture_evidence": capture_evidence,
        "frame_registration": frame_registration,
        "estimated_envelope": estimated_envelope,
        "spatial_frame": spatial_frame,
        "mesh_vertices": mesh_vertices,
        "mesh_faces": mesh_faces,
        "asset_url": f"/models/{scan_id}/model.glb",
        "point_cloud_url": f"/models/{scan_id}/point-cloud.ply",
        "mesh_obj_url": f"/models/{scan_id}/mesh.obj" if representation == "surface-mesh" else None,
    }
