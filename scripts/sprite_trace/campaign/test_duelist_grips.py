"""Equipment contact regressions independent of the two campaign assets."""

import unittest
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np
from duelist_grips import handle, roles, seat
from scipy.spatial.transform import Rotation


class Buckler(unittest.TestCase):
    def test_brackets_update_existing_index_and_color_ranges(self):
        source = [
            np.arange(3, dtype=np.uint16)[:, None],
            np.eye(3, dtype=np.float32),
            np.eye(3, dtype=np.float32),
            np.ones((3, 3), dtype=np.float32),
        ]
        actor = SimpleNamespace(
            names={"Shield": 0}, nodes=[SimpleNamespace(mesh=0)], get=source.__getitem__
        )
        doc = {
            "meshes": [
                {
                    "primitives": [
                        {
                            "indices": 0,
                            "attributes": {"POSITION": 1, "NORMAL": 2, "COLOR_0": 3},
                        }
                    ]
                }
            ],
            "accessors": [
                {"min": v.min(0).tolist(), "max": v.max(0).tolist()} for v in source
            ],
            "bufferViews": [],
        }
        data = bytearray()
        handle(actor, doc, data, 32)
        for src, acc in zip(source, doc["accessors"], strict=True):
            view = doc["bufferViews"][acc["bufferView"]]
            full = np.frombuffer(
                data,
                dtype=src.dtype,
                offset=view["byteOffset"],
                count=acc["count"] * src.shape[1],
            ).reshape(-1, src.shape[1])
            self.assertGreater(len(full), len(src))
            np.testing.assert_array_equal(full[: len(src)], src)
            self.assertEqual(full.min(0).tolist(), acc["min"])
            self.assertEqual(full.max(0).tolist(), acc["max"])


class GripTargets(unittest.TestCase):
    def setUp(self):
        self.actor = SimpleNamespace(
            names={"Axe": 0, "RightHand": 1, "LeftHand": 2, "Shield": 3, "Sword": 4}
        )
        self.world = np.tile(np.eye(4), (4, 5, 1, 1))

    def test_playback_places_haft_through_both_closed_palms(self):
        self.world[:, 1, :3, 3] = [8, 4, 0]
        self.world[:, 2, :3, 3] = [2, -4, 0]
        q = np.tile([0.0, 0.0, 0.0, 1.0], (4, 1))
        tr = {("Axe", "translation"): np.zeros((4, 3)), ("Axe", "rotation"): q}
        hands = {s: (None, np.zeros(3), np.array([0, 1, 0])) for s in ("Left", "Right")}
        held = {s: np.array([True, True, True, False]) for s in hands}
        with patch("duelist_grips.world_matrices", return_value=self.world):
            shift, angle = seat(self.actor, "Scatlock", tr, 1, hands, held)
        axis = Rotation.from_quat(tr["Axe", "rotation"]).as_matrix()[:3, :, 1]
        for i in [1, 2]:
            relative = self.world[:3, i, :3, 3] - tr["Axe", "translation"][:3]
            np.testing.assert_allclose(np.cross(relative, axis), 0, atol=1e-8)
        self.assertTrue(np.all(shift[:3] > 0))
        self.assertTrue(np.all(angle[:3] > 0))
        self.assertEqual(shift[3], 0)
        self.assertEqual(angle[3], 0)

    def test_scattered_wrist_traces_reserve_two_glove_widths(self):
        self.world[:, 1, 1, 3] = [-7, 12, 10, 8]
        self.world[:, 2, 1, 3] = [-8, 10, -3, 4]
        self.world[-1, 0, :3, :3] = 0
        grips = roles(self.actor, "Scatlock", self.world, 1)
        for side in grips:
            np.testing.assert_array_equal(grips[side][0], [True, True, True, False])
        high = grips["Right"][1][:3, 1]
        low = grips["Left"][1][:3, 1]
        self.assertTrue(np.all(high - low >= 8 - 1e-8))
        self.assertTrue(np.all(high <= 14.4))
        self.assertTrue(np.all(low >= -6.8))
        self.assertEqual((high[2], low[2]), (10, -3))

    def test_ladder_hand_can_release_the_axe(self):
        self.world[0, 2, 0, 3] = 17
        grips = roles(self.actor, "Scatlock", self.world, 1)
        self.assertTrue(grips["Right"][0][0])
        self.assertFalse(grips["Left"][0][0])

    def test_trainer_grasps_the_rear_handle_only_when_visible(self):
        self.world[0, 3, :3, :3] = 0
        grips = roles(self.actor, "Trainer", self.world, 1)
        np.testing.assert_array_equal(grips["Left"][0], [False, True, True, True])
        np.testing.assert_allclose(grips["Left"][1][1], [0, 0, -2.65])
        np.testing.assert_allclose(grips["Right"][1], 0)


if __name__ == "__main__":
    unittest.main()
