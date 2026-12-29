"""Set MERRY_BOW_GLB to check all native keys of a restored MerryManBow."""

import os
import unittest
from pathlib import Path
from types import SimpleNamespace

import numpy as np
from archer_playback import arrow_collisions
from archer_restore_wood import bow
from carryfit import subset
from guard_restore_ik import arm, norm
from halberd import prop_scale
from hand_intersections import HandSurfaces
from john_restore_playback import read
from merry_bow_restore import BANK, GRIPS, HEIGHT, build, field_bow, goals
from restore_outlaws import geometry
from scipy.spatial.transform import Rotation
from stock_playback import world_matrices


class MerryBow(unittest.TestCase):
    def test_taper_keeps_handle_and_string_seats(self):
        source, _, _, faces = bow()
        v, n, _, f = field_bow()
        np.testing.assert_array_equal(faces, f)
        handle = np.abs(source[:, 1]) < 0.1
        np.testing.assert_array_equal(v[handle], source[handle])
        center = source[:-2].reshape(-1, 16, 3).mean(1)
        np.testing.assert_allclose(v[:-2].reshape(-1, 16, 3).mean(1), center, atol=1e-8)
        np.testing.assert_allclose(np.linalg.norm(n, axis=1), 1.0, atol=1e-6)

    def test_carry_melee_draw_and_stow(self):
        actor = SimpleNamespace(
            names={"Bow": 0, "Arrow": 1, "LeftHand": 2, "RightHand": 3}
        )
        w = np.tile(np.eye(4), (4, 4, 1, 1))
        w[:, 1, :3, :3] = 0
        w[2, 1] = np.eye(4)
        w[2, 1, :3, 3] = [0, 0, -0.75]
        w[3, 0, :3, :3] = 0
        w[1, 2, 1, 3] = 0.2
        w[1, 3, 1, 3] = -0.2
        left, lp, ld = goals(actor, w, 30, "Left")
        right, rp, rd = goals(actor, w, 30, "Right")
        np.testing.assert_array_equal(left, [True, True, True, False])
        np.testing.assert_array_equal(right, [False, True, True, False])
        np.testing.assert_allclose(rp[2], [0, 0, -22.5])
        np.testing.assert_allclose(lp[1], [0, 5.5, rp[1, 2]])
        self.assertLess(lp[1, 2], 0)
        self.assertLess(ld[1, 1], 0)
        self.assertGreater(rd[1, 1], 0)

    def test_does_not_replace_restored_input(self):
        p = Path("MerryManBow.glb")
        with self.assertRaisesRegex(ValueError, "separate output"):
            build(p, p)

    @unittest.skipUnless(os.getenv("MERRY_BOW_GLB"), "Set MERRY_BOW_GLB")
    def test_contacts(self):
        a, d = subset(Path(os.environ["MERRY_BOW_GLB"]), ())
        px = prop_scale(a, BANK)
        surfaces = HandSurfaces(a)
        np.testing.assert_array_equal(a.j[a.w == 0], 0)
        for clip in d["animations"]:
            name = clip["name"]
            with self.subTest(name=name):
                times, tr, _ = read(a, clip)
                self.assertEqual(len(times), len(clip["extras"]["frames"]) + 1)
                w = world_matrices(a, tr)[:-1]
                self.assertEqual(list(surfaces.intersections(w, px)), [])
                bow = w[:, a.names["Bow"]]
                arrow = w[:, a.names["Arrow"]]
                shown = norm(arrow[:, :3, 1])[:, 0] > 0.01
                if shown.any():
                    self.assertEqual(list(arrow_collisions(a, w, px)), [])
                    nocked = shown.copy()
                    if name == "TransitionLoadingBow":
                        nocked[:4] = False
                    if name == "TransitionUnloadBow":
                        nocked[1:] = False
                    for string in ["Upper string", "Lower string"]:
                        line = w[:, a.names[string]]
                        tip = line[:, :3, 3] + HEIGHT * line[:, :3, 1]
                        np.testing.assert_allclose(
                            tip[nocked], arrow[nocked, :3, 3], atol=2e-5
                        )
                for side in ("Left", "Right"):
                    for node in ("Arm", "ForeArm", "Hand"):
                        q = Rotation.from_quat(tr[side + node, "rotation"])
                        self.assertLess(
                            (q[1:] * q[:-1].inv()).magnitude().max(), np.deg2rad(148)
                        )
                    curl = tr.get((side + "Curl1", "rotation"))
                    if curl is None:
                        continue
                    center, _ = geometry(a, BANK, side, GRIPS)
                    _, x, m, _ = arm(a, side, w, px)
                    palm = x[:, 3] + m[:, 3] @ center
                    held = (
                        Rotation.from_quat(curl[:-1]).magnitude()
                        > GRIPS[BANK, side][2][0] * 0.999
                    )
                    offset = palm - bow[:, :3, 3] * px
                    along = (offset * bow[:, :3, 1]).sum(1, keepdims=True)
                    depth = -0.129 * HEIGHT * px * (along / (0.356 * HEIGHT * px)) ** 2
                    error = offset - along * bow[:, :3, 1] - depth * bow[:, :3, 2]
                    if side == "Right":
                        if name in ("TransitionLoadingBow", "TransitionUnloadBow"):
                            k = 1 if name == "TransitionLoadingBow" else 3
                            q = a.names["Quiver"]
                            primitive = a.a.meshes[a.nodes[q].mesh].primitives[0]
                            v = a.get(primitive.attributes.POSITION)
                            quiver = (v @ w[k, q, :3, :3].T + w[k, q, :3, 3]) * px
                            self.assertLess(norm(quiver - palm[k]).min(), 0.02)
                        self.assertTrue(held[shown].all())
                        error[shown] = palm[shown] - arrow[shown, :3, 3] * px
                    np.testing.assert_allclose(error[held], 0, atol=0.003)


if __name__ == "__main__":
    unittest.main()
