import itertools
import unittest
from types import SimpleNamespace

import numpy as np
from scipy.spatial.transform import Rotation

from restore_outlaws import attachment
from restore_outlaws_playback import LINKS, repair_links


class OutlawEquipment(unittest.TestCase):
    def test_draw_changes_hands(self):
        actor = SimpleNamespace(names={"Flail": 0, "RightHand": 1, "LeftHand": 2})
        w = np.tile(np.eye(4), (4, 3, 1, 1))
        w[:2, 1, 0, 3] = 0.4
        w[2:, 2, 0, 3] = 0.4
        for side, expected in (
            ("Right", [False, False, True, True]),
            ("Left", [True, True, False, False]),
        ):
            hold, shield = attachment(
                "TransitionRaisingSword", side, "Flail", w, actor, 30.0
            )
            np.testing.assert_array_equal(hold, expected)
            self.assertFalse(shield.any())

    def test_shield_is_free_at_stowed_endpoint(self):
        actor = SimpleNamespace(names={"Flail": 0, "RightHand": 1})
        w = np.tile(np.eye(4), (5, 2, 1, 1))
        w[:, 1, 0, 3] = 0.4
        for action, k in (("RaisingShield", 0), ("LoweringShield", 4)):
            hold, shield = attachment(action, "Right", "Flail", w, actor, 30.0)
            self.assertFalse(hold.any())
            np.testing.assert_array_equal(shield, np.arange(5) != k)

    def test_links_keep_their_lengths_and_hinge_angles(self):
        rng = np.random.default_rng(42)
        tr = {}
        for name in LINKS:
            tr[name, "translation"] = rng.normal(size=(6, 3))
            tr[name, "rotation"] = Rotation.from_rotvec(
                rng.normal(size=(6, 3))
            ).as_quat()
        original = {k: v.copy() for k, v in tr.items()}
        active = np.arange(6) % 2 == 0
        repair_links(tr, 30.0, active)
        for k, v in tr.items():
            np.testing.assert_array_equal(v[~active], original[k][~active])
            if k[1] == "rotation":
                np.testing.assert_array_equal(v, original[k])
        for i, (prev, child) in enumerate(itertools.pairwise(LINKS)):
            segment = (tr[child, "translation"] - tr[prev, "translation"]) * 30.0
            axis = Rotation.from_quat(tr[prev, "rotation"]).as_matrix()[:, :, 1]
            np.testing.assert_allclose(
                segment[active], axis[active] * (1.68 if i else 12.656)
            )
