"""Exercise multi-action texture calibration and exclusion of repeated poses."""

import unittest
from unittest.mock import patch

import numpy as np

from inverse_texture import aligned_training, diverse_samples


class SamplingTests(unittest.TestCase):
    def test_round_robin_skips_repeated_poses(self):
        groups = {
            "A": [(3, "a"), (2, "b"), (1, "c")],
            "B": [(0, "a"), (1, "d")],
            "C": [(5, "e")],
        }
        self.assertEqual(diverse_samples(groups, 3), {"A": [3, 2], "C": [5]})
        self.assertEqual(diverse_samples(groups), {"A": [3, 2, 1], "B": [1], "C": [5]})

    def test_held_out_signature_also_excluded_from_baseline(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory

        actions = {name: {"id": name} for name in ("Test", "Train")}

        def frames(viewer, bank, name):
            return [
                [
                    [0, 0, png]
                    for png in (
                        ["same"] if name == "Test" else ["same", "good", "poor"]
                    )
                ]
                for _ in range(16)
            ]

        counts = np.zeros((2, 3, 16, 9))
        counts[1, :, :, 0] = 100
        counts[1, 2, :, 1] = 100
        with TemporaryDirectory() as tmp, patch(
            "inverse_texture._catalog", return_value={"guard": {"actions": actions}}
        ), patch("pose_matches.embedded_frames", side_effect=frames), patch(
            "inverse_texture._training", return_value={"Train": [0], "Test": [0]}
        ):
            path = Path(tmp) / "scores.npz"
            np.savez(path, Train=counts, Test=counts[:, :1])
            self.assertEqual(aligned_training("guard", path, ("Test",)), {"Train": [1]})
