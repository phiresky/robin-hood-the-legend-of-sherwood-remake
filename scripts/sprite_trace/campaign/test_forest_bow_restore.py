"""Regression checks for the ten connected clips on restored forest Robin."""

import json
import os
import unittest
from pathlib import Path
from unittest.mock import patch

import forest_bow_restore as restore
import forest_contacts
import numpy as np
from forest_carry import ACTIONS, source
from forest_sling import quiver
from forest_wait import STUDS
from mesh_contacts import intersects
from repair_cast import tracks_for
from scipy.spatial.transform import Rotation
from stock_playback import world_matrices


class BowRestore(unittest.TestCase):
    def test_staff_knots(self):
        fitted = json.loads(Path(restore.__file__).with_suffix(".json").read_text())
        self.assertEqual(
            set(fitted),
            ACTIONS - {restore.STOW, restore.HIGH, restore.LEVEL, restore.LOWER},
        )
        for name, knots in fitted.items():
            time, dx, dz, tx, tz = np.array(knots).T
            self.assertEqual(time[0], 0)
            self.assertTrue((np.diff(time) > 0).all())
            N = int(time[-1]) + 2
            t = {
                ("Staff", "translation"): np.zeros((N, 3)),
                ("Staff", "rotation"): Rotation.identity(N).as_quat(),
            }
            restore.staff(t, name, 32, fitted)
            rows = time.astype(int)
            np.testing.assert_allclose(
                t["Staff", "translation"][rows] * 32, np.c_[dx, dx * 0, dz]
            )
            axis = Rotation.from_quat(t["Staff", "rotation"][rows]).as_matrix()[:, :, 1]
            np.testing.assert_allclose(
                36 * axis[:, [0, 2]] / axis[:, 1:2], np.c_[tx, tz], atol=1.0e-7
            )

    def test_equip_matches_idle_without_string(self):
        t = {
            (node, path): np.ones((49, 3))
            for node in ("Bow", "Top string", "Bottom string")
            for path in ("scale", "translation")
        }
        key = "Staff", "translation"
        t[key] = np.ones((49, 3))
        restore.start(t, {key: np.zeros((1, 3))})
        np.testing.assert_array_equal(t[key][0], np.zeros(3))
        np.testing.assert_array_equal(t[key][-1], np.ones(3))
        for node in ("Bow", "Top string", "Bottom string"):
            scale = t[node, "scale"]
            self.assertFalse(scale[0].any())
            self.assertTrue((np.diff(scale, axis=0) > 0).all())

    @unittest.skipUnless(
        os.getenv("FOREST_BOW"), "Set FOREST_BOW to the uncompressed RobinHood.glb"
    )
    def test_shared_native_poses(self):
        a, d = restore.subset(
            Path(os.environ["FOREST_BOW"]), tuple(sorted(ACTIONS | {restore.IDLE}))
        )
        px = restore.prop_scale(a, "RobinHood")
        idle = restore.pose(
            a, next(c for c in d["animations"] if c["name"] == restore.IDLE), px
        )
        seen = {}
        for c in a.a.animations:
            if c.name not in ACTIONS:
                continue
            t = tracks_for(a, c)
            if c.name == restore.EQUIP:
                for key, v in idle.items():
                    np.testing.assert_allclose(t[key][0], v[0], atol=1e-6)
            mats = world_matrices(a, t)
            for i in range(len(c.extras["frames"])):
                key = source(c.name, i)
                frame = mats[i * restore.STEPS].copy()
                frame[~frame[:, :3, :3].any(axis=(1, 2))] = 0
                np.testing.assert_allclose(
                    frame, seen.setdefault(key, frame), atol=2e-6
                )
        self.assertEqual(len(seen), 22)

    @unittest.skipUnless(
        os.getenv("FOREST_BOW_CONTACTS"),
        "Set FOREST_BOW_CONTACTS to the uncompressed RobinHood.glb for a dense audit",
    )
    def test_clearance(self):
        # Apply the waiting rig's two flexible stud exclusions to the
        # shared bow audit. Keep the studs active against every prop.
        def mounted(a, m, px):
            nonlocal current, body
            current, faces = quiver(a, m, px)
            body = a.faces
            return current, faces

        def audit(v, f, axes, p, g):
            if v is current and g is body:
                for k, vertex, _ in STUDS:
                    self.assertLess(np.linalg.norm(v[k + 3] - p[vertex]), 0.0001)
                f = f[np.all((f < 798) | (f >= 866), axis=1)]
            return intersects(v, f, axes, p, g)

        current = body = None
        with (
            patch.object(forest_contacts, "quiver", mounted),
            patch.object(forest_contacts, "intersects", audit),
        ):
            count, _ = forest_contacts.check(
                Path(os.environ["FOREST_BOW_CONTACTS"]), samples=2, staff=True
            )
        self.assertEqual(count, 3476)
