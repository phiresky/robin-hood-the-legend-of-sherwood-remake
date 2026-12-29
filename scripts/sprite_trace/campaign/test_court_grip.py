"""Court grip regressions and optional checks against the five restored GLBs."""

import os
import unittest
from pathlib import Path
from types import SimpleNamespace

import numpy as np
from carryfit import subset
from court_grip import grasp, layout, palm_frame
from leg_posture import leg_tracks, orientation
from stock_playback import world_matrices


class Grip(unittest.TestCase):
    def setUp(self):
        self.actor = SimpleNamespace(names={"RightHand": 0})
        self.w = np.tile(np.eye(4), (4, 1, 1, 1))
        self.tr = {
            ("Sword", "scale"): np.ones((4, 3)),
            ("Sword", "translation"): np.zeros((4, 3)),
            ("Scabbard", "translation"): np.tile([0.0, 0.11, 0], (4, 1)),
        }

    def test_sheathed_sword_is_not_grabbed(self):
        self.assertFalse(grasp(self.w, self.tr, self.actor).any())

    def test_drawing_and_dropping(self):
        self.tr["Scabbard", "translation"][1:, 1] = 0.5
        self.tr["Sword", "scale"][2] = 0
        self.w[3, 0, 1, 3] = 0.8
        self.assertEqual(
            grasp(self.w, self.tr, self.actor).tolist(), [True, True, False, False]
        )

    def test_finger_layout(self):
        for bank in ("Sherif", "Guisbourne", "Longchamp", "Longchamp Dead"):
            plan, scale = layout(bank)
            self.assertEqual(len(plan.pivots), 5)
            self.assertGreater(-plan.grasp[1] / scale, 0.08)
            self.assertLess(-plan.grasp[1] / scale, 0.22)


@unittest.skipUnless(
    os.getenv("COURT_INPUT") and os.getenv("COURT_OUTPUT"),
    "Set COURT_INPUT and COURT_OUTPUT to GLB directories",
)
class CourtGLBs(unittest.TestCase):
    def test_preserve_surface_timing_and_contact(self):
        for bank in ("Sherif", "sherif", "Guisbourne", "Longchamp", "Longchamp Dead"):
            with self.subTest(bank=bank):
                src, dst = [
                    subset(Path(os.environ[var]) / (bank + ".glb"), ())
                    for var in ("COURT_INPUT", "COURT_OUTPUT")
                ]
                a, old = src
                b, new = dst
                np.testing.assert_array_equal(a.uv, b.uv)
                np.testing.assert_array_equal(a.v, b.v)
                np.testing.assert_allclose(
                    a.skin(a.transforms()), b.skin(b.transforms()), atol=1e-5
                )
                bind = b.transforms()
                hand = b.names["RightHand"]
                plan, scale = layout("Sherif" if bank == "sherif" else bank)
                grasp_axis = palm_frame("Right") @ plan.grasp / scale
                for c, d in zip(old["animations"], new["animations"], strict=True):
                    self.assertEqual(c["name"], d["name"])
                    self.assertEqual(c["extras"], d["extras"])
                    np.testing.assert_array_equal(
                        a.get(c["samplers"][0]["input"]),
                        b.get(d["samplers"][0]["input"]),
                    )
                    before = leg_tracks(a, c)
                    after = leg_tracks(b, d)
                    if bank == "Guisbourne" and d["name"] == "FallingBackSword":
                        q = after["RightForeArm", "rotation"]
                        half = np.abs((q[:-1] * q[1:]).sum(1)).clip(0, 1)
                        self.assertLess(np.degrees(2 * np.arccos(half)).max(), 145)
                    for key, v in before.items():
                        if not key[0].endswith(("Arm", "Hand")) and key != (
                            "Sword",
                            "translation",
                        ):
                            np.testing.assert_array_equal(v, after[key])
                    if d["name"] in (
                        "WalkingSword",
                        "WaitingSword",
                        "StrafingRightSword",
                        "StrafingLeftSword",
                    ):
                        world = world_matrices(b, after)
                        hand_world = world[:, hand]
                        palm = (
                            hand_world[:, :3, 3]
                            + orientation(hand_world)
                            @ orientation(bind[hand]).T
                            @ grasp_axis
                        )
                        np.testing.assert_allclose(
                            palm, after["Sword", "translation"], atol=1.0e-5
                        )
