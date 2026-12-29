"""Run with MERRY_BOW_GLB and MERRY_BOW_DENSE for full contact regression."""

import os
import unittest
from pathlib import Path

import numpy as np
from archer_playback import arrow_collisions
from carryfit import subset
from cast_export import game_keys
from guard_restore_ik import norm
from halberd import prop_scale
from hand_intersections import HandSurfaces
from john_restore_playback import read, sample
from merry_bow_playback import LINES, SIDES, build, geometry, palms, position, rest
from merry_bow_restore import BANK, GRIPS, HEIGHT
from scipy.spatial.transform import Rotation
from stock_playback import world_matrices


class Playback(unittest.TestCase):
    def test_bow_grip_on_either_limb(self):
        w = np.tile(np.eye(4), (2, 1, 1))
        w[:, :3, 3] = [0.5, 0.4, 0.6]
        y = np.array([[-6.0], [6.0]])
        v = rest(w, y, 32)
        np.testing.assert_allclose(position(w[:, :3, 3] * 32 + v, w, 32), y)
        self.assertLess(v[0, 2], 0)
        self.assertEqual(v[0, 2], v[1, 2])

    def test_preserve_source(self):
        with self.assertRaisesRegex(ValueError, "separate output"):
            build(Path("a.glb"), Path("a.glb"))

    @unittest.skipUnless(
        os.getenv("MERRY_BOW_GLB") and os.getenv("MERRY_BOW_DENSE"),
        "Set both MerryManBow test paths",
    )
    def test_native_keys_and_intervals(self):
        old, source = subset(Path(os.environ["MERRY_BOW_GLB"]), ())
        a, d = subset(Path(os.environ["MERRY_BOW_DENSE"]), ())
        px = prop_scale(a, BANK)
        hands = {side: geometry(a, BANK, side, GRIPS) for side in SIDES}
        surfaces = HandSurfaces(a)
        for c, previous in zip(d["animations"], source["animations"], strict=True):
            with self.subTest(name=c["name"]):
                t, tr, mode = read(a, c)
                times, orig, original_mode = read(old, previous)
                self.assertEqual(c["name"], previous["name"])
                self.assertEqual(c["extras"], previous["extras"])
                self.assertEqual(mode, original_mode)
                idx = game_keys(c["extras"], t)
                np.testing.assert_array_equal(t[idx], times)
                for key, values in orig.items():
                    np.testing.assert_array_equal(tr[key][idx], values)
                for state in (tr, sample(tr, mode)):
                    w = world_matrices(a, state)
                    self.assertEqual(list(surfaces.intersections(w, px)), [])
                    self.assertEqual(list(arrow_collisions(a, w, px)), [])
                    bow = w[:, a.names["Bow"]]
                    shown = norm(bow[:, :3, 1])[:, 0] > 0.999
                    if not shown.any():
                        continue
                    arrow = w[:, a.names["Arrow"]]
                    points = palms(a, w, px, hands)
                    nocks = []
                    for name in LINES:
                        line = w[:, a.names[name]]
                        nocks.append((line[:, :3, 3] + HEIGHT * line[:, :3, 1]) * px)
                    self.assertLess(norm(nocks[0][shown] - nocks[1][shown]).max(), 0.12)
                    for i, side in enumerate(SIDES):
                        key = side + "Curl1", "rotation"
                        if key not in state:
                            continue
                        active = shown & (
                            Rotation.from_quat(state[key]).magnitude()
                            > GRIPS[BANK, side][2][0] * 0.999
                        )
                        along = position(points[:, i], bow, px)
                        target = bow[:, :3, 3] * px + rest(bow, along, px)
                        if side == "Right":
                            drawn = norm(arrow[:, :3, 1])[:, 0] > 0.01
                            target[drawn] = arrow[drawn, :3, 3] * px
                        if active.any():
                            self.assertLess(
                                norm((target - points[:, i])[active]).max(), 0.14
                            )


if __name__ == "__main__":
    unittest.main()
