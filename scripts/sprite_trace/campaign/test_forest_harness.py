"""Motion, contact and preservation checks for forest_harness."""

import os
import unittest
from pathlib import Path

import numpy as np
from scipy.spatial.transform import Rotation
from scripts.third_person.actors import Model

import forest_harness as fit
from carryfit import subset
from forest_sling import quiver
from forest_wait import STUDS
from guard_restore_playback import read_tracks
from halberd import prop_scale
from stock_playback import world_matrices


class HarnessControls(unittest.TestCase):
    def test_share_turn_through_bent_spine(self):
        def forward(tr):
            frame = Rotation.identity(2)
            origins = np.zeros((2, 3))
            for joint in fit.SPINE:
                frame = frame * Rotation.from_quat(tr[joint, "rotation"])
                origins += frame.apply([0.0, 0.12, 0.0])
            return origins, frame.as_matrix()

        tr = {}
        for joint, tilt, turn in zip(
            fit.SPINE, (22, -15, 4), (-90, 94, 6), strict=True
        ):
            q = Rotation.from_euler("xy", [tilt, turn], degrees=True)
            tr[joint, "rotation"] = np.stack((q.as_quat(), -q.as_quat()))
        before = forward(tr)
        fit.balance(tr, np.ones(2))
        for name, expected in zip(fit.SPINE, (3, 4, 3), strict=True):
            q = tr[name, "rotation"]
            angle = np.degrees(2 * np.arctan2(q[:, 1], q[:, 3]))
            np.testing.assert_allclose((angle + 180) % 360 - 180, expected, atol=5.0e-5)
        for actual, old in zip(forward(tr), before, strict=True):
            np.testing.assert_allclose(actual, old, atol=1.0e-7)

    def test_staff_moves_on_the_action_clock(self):
        # The second pose lasts three times as long as the first.
        t = np.interp(np.arange(97), [0, 48, 96], [0.0, 0.04, 0.16])
        x = np.column_stack((t, 0 * t, 3 * t))
        q = Rotation.from_rotvec(x).as_quat()
        tr = {("Staff", "translation"): x.copy(), ("Staff", "rotation"): q.copy()}
        tr["Staff", "translation"][47] = 80
        with self.assertRaises(ValueError):
            fit.staff(tr, t, [0, 96])
        fit.staff(tr, t, [0, 48, 96])
        np.testing.assert_allclose(tr["Staff", "translation"], x, atol=5.0e-7)
        np.testing.assert_allclose(tr["Staff", "rotation"], q, atol=5.0e-7)

    def test_quiver_holds_while_arrow_passes_the_lip(self):
        data = fit.controls()[fit.LOAD]
        t = np.arange(6 * fit.STEPS + 1)
        tr = {}
        for name in ("Staff", "Quiver mount"):
            tr[name, "translation"] = np.zeros((len(t), 3))
            tr[name, "rotation"] = np.tile([0.0, 0.0, 0.0, 1.0], (len(t), 1))
        before = tr.copy()
        fit.equipment(tr, fit.LOAD, t, data["motion"])
        for path in ("rotation", "translation"):
            key = "Quiver mount", path
            np.testing.assert_array_equal(tr[key][46:75], before[key][46:75])
            self.assertFalse(np.array_equal(tr[key][0], before[key][0]))
            self.assertFalse(np.array_equal(tr[key][-1], before[key][-1]))


@unittest.skipUnless(
    os.getenv("FOREST_HARNESS"), "Set FOREST_HARNESS to the fitted preview"
)
class HarnessExport(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.src = Path(os.environ["FOREST_HARNESS"])
        cls.actor, doc = subset(cls.src, ())
        cls.px = prop_scale(cls.actor, "RobinHood")
        cls.clips = {c["name"]: c for c in doc["animations"]}

    def test_exact_handoffs(self):
        a = self.actor
        poses = {}
        for name in (*fit.COUNTS, *fit.REPLAY):
            _, tr, _ = read_tracks(a, self.clips[name])
            poses[name] = world_matrices(a, {k: x[[0, -2, -1]] for k, x in tr.items()})
            np.testing.assert_array_equal(poses[name][1], poses[name][2], err_msg=name)
        surfaces = [a.names[k] for k in (fit.ARROW, fit.POINT, fit.NOCK)]
        body = np.delete(np.arange(len(a.nodes)), surfaces)
        ready = poses[fit.LOAD][0, body]
        for name in (fit.EQUIP, fit.PULL, *fit.SHOTS):
            np.testing.assert_array_equal(ready, poses[name][1, body], err_msg=name)
        for aim, shot, pose in [
            (fit.LEVEL, fit.SHOT, fit.LOAD),
            (fit.HIGH, fit.SHOT + "Up", fit.RAISE),
        ]:
            np.testing.assert_array_equal(poses[aim][0], poses[shot][0], err_msg=shot)
            np.testing.assert_array_equal(poses[aim][0], poses[pose][1], err_msg=pose)
        np.testing.assert_array_equal(poses[fit.DIE][1], poses[fit.DEAD][0])

    def test_mount_lengths_and_turns(self):
        for name in fit.COUNTS:
            _, tr, _ = read_tracks(self.actor, self.clips[name])
            for joint in fit.SPINE:
                q = tr[joint, "rotation"].astype(float)
                turn = np.degrees(2 * np.arctan2(q[:, 1], q[:, 3]))
                self.assertLess(
                    np.max(abs((turn + 180) % 360 - 180)), 35.0, (name, joint)
                )
            poses = world_matrices(self.actor, {k: x[:-1:6] for k, x in tr.items()})
            for m in poses:
                vertices, _ = quiver(self.actor, m, self.px)
                for start, _, _ in STUDS:
                    length = np.linalg.norm(vertices[start] - vertices[start + 3])
                    self.assertLess(length, 8.7, name)

    def test_both_staff_tips_turn_smoothly(self):
        for name in fit.COUNTS:
            t, tr, _ = read_tracks(self.actor, self.clips[name])
            c = tr["Staff", "translation"][:-1].astype(float) * self.px
            d = Rotation.from_quat(tr["Staff", "rotation"][:-1]).apply([0.0, 36.0, 0.0])
            dt = np.diff(t[:-1].astype(float))
            for x in (c - d, c + d):
                v = np.diff(x, axis=0) / dt[:, None]
                # Detect a reversal at a pose even with an unchanged silhouette.
                step = np.linalg.norm(np.diff(v, axis=0), axis=1)
                self.assertLess(step.max(), 60.0, name)
                if name == fit.LOAD:
                    self.assertLess(np.linalg.norm(v, axis=1).max(), 100.0)

    @unittest.skipUnless(
        os.getenv("FOREST_PALETTE"), "Set FOREST_PALETTE to the input preview"
    )
    def test_preserve_mesh_materials_and_unrelated_animations(self):
        before = Model(Path(os.environ["FOREST_PALETTE"]))
        after = Model(self.src)
        for key in ("materials", "nodes", "scenes", "textures"):
            self.assertEqual(after.doc[key], before.doc[key])
        self.assertEqual(after.doc["asset"]["extras"]["forestHarness"], 1)
        for old, new in zip(before.doc["meshes"], after.doc["meshes"], strict=True):
            for p, q in zip(old["primitives"], new["primitives"], strict=True):
                self.assertEqual(p["material"], q["material"])
                self.assertEqual(p["attributes"].keys(), q["attributes"].keys())
                np.testing.assert_array_equal(
                    before.get(p["indices"]), after.get(q["indices"])
                )
                for key, index in p["attributes"].items():
                    np.testing.assert_array_equal(
                        before.get(index), after.get(q["attributes"][key])
                    )
        for old, new in zip(
            before.doc["animations"], after.doc["animations"], strict=True
        ):
            name = old["name"]
            self.assertEqual(new["name"], name)
            self.assertEqual(new["extras"], old["extras"], name)
            self.assertEqual(new["channels"], old["channels"], name)
            for x, y in zip(old["samplers"], new["samplers"], strict=True):
                self.assertEqual(x.get("interpolation"), y.get("interpolation"), name)
                np.testing.assert_array_equal(
                    before.get(x["input"]), after.get(y["input"]), err_msg=name
                )
                if name not in fit.COUNTS and name not in fit.REPLAY:
                    np.testing.assert_array_equal(
                        before.get(x["output"]), after.get(y["output"]), err_msg=name
                    )


if __name__ == "__main__":
    unittest.main()
