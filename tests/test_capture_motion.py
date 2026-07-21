"""Unit checks for the inexpensive stationary-capture preflight."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

import cv2
import numpy as np

import trimesh

from backend.app.reconstruction import (
    _bridge_midpoints,
    _capture_motion_diagnostics,
    _clarify_frame_for_tracking,
    _spatial_frame_from_camera_path,
    _trim_mesh_to_observed_support,
    _transform_point_cloud,
)


class CaptureMotionDiagnosticsTests(unittest.TestCase):
    def _write_sequence(self, directory: Path, *, moving: bool) -> None:
        rng = np.random.default_rng(42)
        base = rng.integers(0, 256, size=(180, 320), dtype=np.uint8)
        cv2.rectangle(base, (40, 45), (150, 135), 255, 3)
        cv2.putText(base, "room", (175, 110), cv2.FONT_HERSHEY_SIMPLEX, 1, 20, 3)
        for index in range(12):
            if moving:
                transform = np.float32([[1, 0, index * 10], [0, 1, 0]])
                frame = cv2.warpAffine(base, transform, (320, 180), borderMode=cv2.BORDER_REFLECT)
            else:
                frame = base
            cv2.imwrite(str(directory / f"frame_{index + 1:04d}.jpg"), frame)

    def test_stationary_views_are_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            images = Path(temporary_directory)
            self._write_sequence(images, moving=False)
            diagnostics = _capture_motion_diagnostics(images)

        self.assertTrue(diagnostics["stationary"])
        self.assertGreaterEqual(diagnostics["low_motion_fraction"], 0.70)

    def test_moving_views_are_not_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            images = Path(temporary_directory)
            self._write_sequence(images, moving=True)
            diagnostics = _capture_motion_diagnostics(images)

        self.assertFalse(diagnostics["stationary"])
        self.assertGreater(diagnostics["median_feature_motion_px"] or 0.0, 6.0)

    def test_camera_path_creates_a_relative_horizontal_frame(self) -> None:
        angles = np.linspace(0, 2 * np.pi, 16, endpoint=False)
        camera_centres = np.column_stack((2.0 * np.cos(angles), np.full_like(angles, 1.5), 2.0 * np.sin(angles)))
        floor = np.array([[x, 0.0, z] for x in (-3.0, 3.0) for z in (-2.0, 2.0)])
        ceiling = floor + np.array([0.0, 2.6, 0.0])
        cloud = trimesh.points.PointCloud(np.vstack((floor, ceiling)))

        frame, transform = _spatial_frame_from_camera_path(camera_centres, cloud)
        self.assertTrue(frame["applied"])
        self.assertIsNotNone(transform)
        self.assertGreater(frame["parallax_ratio"], 0.01)

        aligned = _transform_point_cloud(cloud, transform)
        self.assertAlmostEqual(float(np.percentile(aligned.vertices[:, 1], 2)), 0.0, places=6)
        self.assertGreater(float(np.ptp(aligned.vertices[:, 1])), 2.0)

    def test_near_fixed_camera_path_has_no_usable_parallax(self) -> None:
        camera_centres = np.array([[0.001 * index, 1.5, 0.0] for index in range(8)])
        cloud = trimesh.points.PointCloud(np.array([[x, y, z] for x in (-4.0, 4.0) for y in (0.0, 3.0) for z in (-3.0, 3.0)]))

        frame, _ = _spatial_frame_from_camera_path(camera_centres, cloud)
        self.assertLess(frame["parallax_ratio"], 0.01)

    def test_weak_adjacent_overlap_gets_a_bridge_timestamp(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            images = Path(temporary_directory)
            first = np.zeros((240, 320, 3), dtype=np.uint8)
            second = np.full_like(first, 255)
            first_path = images / "first.jpg"
            second_path = images / "second.jpg"
            cv2.imwrite(str(first_path), first)
            cv2.imwrite(str(second_path), second)
            bridge_times = _bridge_midpoints(
                [
                    {"timestamp": 2.0, "path": first_path},
                    {"timestamp": 6.0, "path": second_path},
                ],
                1,
            )

        self.assertEqual(bridge_times, [4.0])

    def test_frame_clarification_keeps_geometry_and_reports_trackability(self) -> None:
        rng = np.random.default_rng(7)
        frame = rng.integers(96, 126, size=(180, 320, 3), dtype=np.uint8)
        cv2.rectangle(frame, (45, 40), (170, 140), (130, 130, 130), 2)
        clarified, source_features, tracking_features, was_clarified = _clarify_frame_for_tracking(frame)

        self.assertEqual(clarified.shape, frame.shape)
        self.assertGreaterEqual(source_features, 0)
        self.assertGreaterEqual(tracking_features, source_features)
        self.assertIsInstance(was_clarified, bool)

    def test_frame_extraction_keeps_an_untouched_colour_source(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            video_path = root / "walkthrough.mp4"
            images = root / "tracking-images"
            source_images = root / "source-images"
            writer = cv2.VideoWriter(str(video_path), cv2.VideoWriter_fourcc(*"mp4v"), 10, (320, 180))
            texture = np.random.default_rng(3).integers(30, 160, size=(180, 320, 3), dtype=np.uint8)
            for index in range(50):
                frame = np.roll(texture, index * 3, axis=1).copy()
                cv2.rectangle(frame, (45, 40), (165, 140), (220, 190, 120), 2)
                writer.write(frame)
            writer.release()

            from backend.app.reconstruction import extract_frames

            count = extract_frames(video_path, images, lambda *_: None, quick=True, source_images_path=source_images)
            manifest = __import__("json").loads((images / "frame-preparation.json").read_text(encoding="utf-8"))
            source_count = len(list(source_images.glob("frame_*.jpg")))

        self.assertEqual(count, source_count)
        self.assertTrue(all("source_file" in frame for frame in manifest["frames"]))

    def test_mesh_refinement_removes_an_unsupported_surface_patch(self) -> None:
        grid = np.array([[x, y, 0.0] for x in np.linspace(0.0, 1.0, 12) for y in np.linspace(0.0, 1.0, 12)])
        cloud = trimesh.points.PointCloud(grid)
        side = 8
        supported_vertices = np.array([[x / (side - 1), y / (side - 1), 0.0] for y in range(side) for x in range(side)])
        supported_faces = []
        for y in range(side - 1):
            for x in range(side - 1):
                top_left = y * side + x
                supported_faces.extend(((top_left, top_left + 1, top_left + side), (top_left + 1, top_left + side + 1, top_left + side)))
        mesh = trimesh.Trimesh(
            vertices=np.vstack((supported_vertices, np.array([
                [8.0, 0.0, 0.0], [9.0, 0.0, 0.0], [8.0, 1.0, 0.0],
            ]))),
            faces=np.vstack((np.array(supported_faces), np.array([[len(supported_vertices), len(supported_vertices) + 1, len(supported_vertices) + 2]]))),
            process=False,
        )
        refined = _trim_mesh_to_observed_support(mesh, cloud)

        self.assertEqual(len(refined.faces), len(supported_faces))


if __name__ == "__main__":
    unittest.main()
