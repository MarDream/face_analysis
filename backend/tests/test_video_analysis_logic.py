import unittest
from types import SimpleNamespace

import numpy as np

from app.core.matcher import cosine_similarity, normalize_embedding
from app.services.video_service import (
    SingleTargetTrackState,
    _detect_faces_with_roi_fallback,
    _infer_single_target_presence,
    _load_face_embeddings,
)


class MatcherContractTests(unittest.TestCase):
    def test_normalize_embedding_returns_unit_float32_vector(self):
        embedding = normalize_embedding(np.array([3.0, 4.0], dtype=np.float64))

        self.assertIsNotNone(embedding)
        self.assertEqual(embedding.dtype, np.float32)
        self.assertAlmostEqual(float(np.linalg.norm(embedding)), 1.0, places=6)
        self.assertAlmostEqual(
            cosine_similarity(embedding, embedding, normalized=True),
            1.0,
            places=6,
        )

    def test_normalize_embedding_rejects_zero_vector(self):
        self.assertIsNone(normalize_embedding(np.zeros(4, dtype=np.float32)))


class VideoServiceHelperTests(unittest.TestCase):
    def test_load_face_embeddings_normalizes_database_vectors(self):
        face = SimpleNamespace(
            id="face-1",
            embedding=np.array([6.0, 8.0], dtype=np.float32).tobytes(),
        )

        loaded = _load_face_embeddings(["face-1"], [face])

        self.assertIn("face-1", loaded)
        self.assertAlmostEqual(float(np.linalg.norm(loaded["face-1"])), 1.0, places=6)

    def test_spatial_candidate_does_not_hold_after_identity_window_without_flow(self):
        track_state = SingleTargetTrackState(
            bbox=np.array([10, 10, 30, 30], dtype=np.float32),
            last_confirmed_ts=0.0,
            last_tracked_ts=-1.0,
            last_present_ts=-1.0,
        )
        frame = np.zeros((64, 64, 3), dtype=np.uint8)
        candidate = {"bbox": np.array([12, 12, 32, 32], dtype=np.float32)}

        self.assertFalse(
            _infer_single_target_presence(
                track_state,
                timestamp=1.0,
                frame=frame,
                spatial_candidate=candidate,
            )
        )

    def test_recent_flow_can_short_hold_presence(self):
        track_state = SingleTargetTrackState(
            bbox=np.array([10, 10, 30, 30], dtype=np.float32),
            track_points=np.array([[[15.0, 15.0]]], dtype=np.float32),
            last_confirmed_ts=0.0,
            last_tracked_ts=0.75,
            last_present_ts=-1.0,
        )

        self.assertTrue(_infer_single_target_presence(track_state, timestamp=1.0))

    def test_roi_fallback_ignores_spatially_inconsistent_roi_face(self):
        frame = np.zeros((120, 120, 3), dtype=np.uint8)
        reference_bbox = np.array([10, 10, 30, 30], dtype=np.float32)
        calls = []

        def fake_detect(_image, det_size):
            calls.append(_image.shape[:2])
            if len(calls) == 1:
                return [{"bbox": np.array([80, 80, 100, 100], dtype=np.float32)}]
            return [{"bbox": np.array([12, 12, 32, 32], dtype=np.float32)}]

        faces = _detect_faces_with_roi_fallback(
            frame=frame,
            detect_faces_func=fake_detect,
            det_size=(640, 640),
            reference_bbox=reference_bbox,
        )

        self.assertEqual(len(calls), 2)
        self.assertEqual(len(faces), 1)


if __name__ == "__main__":
    unittest.main()
