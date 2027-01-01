"""Check both sides of the sewn hem in every Soldier A action."""

import os
import unittest
from pathlib import Path

import numpy as np

import shield_falls as falls
import shield_forward as forward
import shield_hem as hem
import shield_rise as rise
from carryfit import subset
from forest_fall import midpoints
from guard_restore_playback import read_tracks
from halberd import prop_scale
from mesh_contacts import first_self_pair
from skin import skin_batch, skin_rows
from stock_playback import world_matrices
from test_greatsword_falls import samples
from test_shield_falls import check_handles, check_mesh


class Surface(unittest.TestCase):
    def test_bad_seams(self):
        faces = np.array([[0, 1, 2], [0, 2, 3], [0, 3, 1], [1, 3, 2]])
        hem.check_surface(faces)
        for bad in [
            faces[1:],
            np.vstack([faces, faces[0]]),
            np.vstack([faces[:-1], faces[-1, ::-1]]),
        ]:
            with self.assertRaises(ValueError):
                hem.check_surface(bad)


def between(tr, modes):
    left = {key: v[:-1] for key, v in tr.items()}
    right = {key: v[1:] for key, v in tr.items()}
    mid = midpoints(left, right)
    for k, mode in modes.items():
        if mode == "STEP":
            mid[k] = left[k]
        elif mode != "LINEAR":
            raise ValueError(f"Unknown track type {mode}")
    return mid


@unittest.skipUnless(
    os.getenv("SHIELD_FORWARD") and os.getenv("SHIELD_HEM"),
    "Set SHIELD_FORWARD and SHIELD_HEM to compare the tunic",
)
class Hem(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.before, cls.old = subset(Path(os.environ["SHIELD_FORWARD"]), ())
        cls.equipped = {**falls.ACTIONS, **rise.ACTIONS, **forward.ACTIONS}
        cls.actor, cls.doc = subset(Path(os.environ["SHIELD_HEM"]), tuple(cls.equipped))
        cls.px = prop_scale(cls.actor, "Soldier A00")
        a = cls.before
        ids = np.unique(a.v, axis=0, return_inverse=True)[1]
        cls.keep = np.unique(hem.sew(a, ids))

    def test_surface(self):
        a = self.actor
        self.assertEqual(len(a.v), 33837)
        self.assertEqual(len(a.faces), 59410)
        _, ids = np.unique(a.v, axis=0, return_inverse=True)
        hem.check_surface(ids[a.faces])
        with self.assertRaises(ValueError):
            hem.sew(a, ids)
        points = a.v[a.faces[-len(hem.LINING) :]] * self.px
        cross = np.cross(points[:, 1] - points[:, 0], points[:, 2] - points[:, 0])
        self.assertGreater(np.linalg.norm(cross, axis=1).min(), 0.02)

    def test_original_attributes_and_rig(self):
        a, b = self.before, self.actor
        for key in ("nodes", "skins", "materials", "extensions"):
            self.assertEqual(self.old[key], self.doc[key])
        np.testing.assert_array_equal(a.inv, b.inv)
        attr = self.old["meshes"][0]["primitives"][0]["attributes"]
        new = self.doc["meshes"][0]["primitives"][0]["attributes"]
        self.assertEqual(attr.keys(), new.keys())
        for key, index in attr.items():
            if key not in {"WEIGHTS_0", "JOINTS_0"}:
                np.testing.assert_array_equal(
                    a.get(index)[self.keep], b.get(new[key]), err_msg=key
                )
        for x, y in zip(self.old["images"], self.doc["images"], strict=True):
            self.assertEqual(a.view(x["bufferView"]), b.view(y["bufferView"]))

        def weights(model):
            m = np.zeros((len(model.v), len(model.ids)))
            np.add.at(m, (np.arange(len(m))[:, None], model.j), model.w)
            return m

        new = weights(b)
        delta = abs(new - weights(a)[self.keep])
        self.assertEqual(np.count_nonzero(delta.max(1) > 1.0e-7), 66)
        self.assertLess(delta.max(), 0.029)
        np.testing.assert_allclose(new.sum(1), 1.0, atol=2.0e-7)
        _, sel, inv = np.unique(b.v, axis=0, return_index=True, return_inverse=True)
        np.testing.assert_allclose(new, new[sel][inv], rtol=0, atol=1.0e-6)

    def test_equipment_after_sewing(self):
        steps = int(os.getenv("SHIELD_STEPS", "1"))
        for clip in self.doc["animations"]:
            name = clip["name"]
            if name in self.equipped:
                with self.subTest(name=name):
                    _, w = samples(self.actor, clip, steps)
                    drawn = name.endswith("Sword")
                    check_handles(
                        self,
                        self.actor,
                        w,
                        self.px,
                        name,
                        drawn,
                        released=name in (forward.DRAWN, forward.ARMED),
                    )
                    check_mesh(self, self.actor, w, self.px, name, drawn)

    def test_all_clips(self):
        a = self.actor
        ids = hem.neighborhood(a.v * self.px, a.faces)
        _, sel, inv = np.unique(
            a.v[ids], axis=0, return_index=True, return_inverse=True
        )
        idx = ids[sel]
        local = np.full(len(a.v), -1)
        local[ids] = inv
        faces = local[a.faces]
        faces = faces[(faces >= 0).all(1)].astype(np.uint32)
        new = skin_rows(a, idx)
        old = skin_rows(self.before, self.keep[idx])
        self.assertIsNone(first_self_pair(a.v[idx] * self.px, faces))
        for previous, clip in zip(
            self.old["animations"], self.doc["animations"], strict=True
        ):
            name = clip["name"]
            self.assertEqual(previous["name"], name)
            self.assertEqual(previous["extras"], clip["extras"], name)
            t, tr, m = read_tracks(a, clip)
            t0, tr0, m0 = read_tracks(self.before, previous)
            self.assertEqual(m, m0)
            np.testing.assert_array_equal(t, t0)
            for key, channel in tr.items():
                np.testing.assert_array_equal(
                    channel, tr0[key], err_msg=f"{name} {key}"
                )
            for label, channels in (("key", tr), ("midpoint", between(tr, m))):
                w = world_matrices(a, channels)[:, a.ids] @ a.inv
                before = skin_batch(old, w) * self.px
                after = skin_batch(new, w) * self.px
                self.assertLess(
                    np.linalg.norm(after - before, axis=-1).max(), 0.36, (name, label)
                )
                for i, v in enumerate(after):
                    self.assertIsNone(first_self_pair(v, faces), (name, i, label))


if __name__ == "__main__":
    unittest.main()
