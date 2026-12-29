"""Close-up Archer geometry, native keys and in-between shot clearance."""

import os
import unittest
from pathlib import Path

import numpy as np
from archer_contacts import LEAN, LOAD, SHOT, SOURCES, UNLOAD, UP
from archer_playback import arrow_collisions
from archer_restore_reach import offsets, reach
from archer_restore_wood import DEPTH, TIP, arrow, bow, cord
from carryfit import subset
from halberd import prop_scale
from repair_cast import tracks_for
from stock_playback import sample_tracks, world_matrices
from trimesh import Trimesh


class ArcherWeapon(unittest.TestCase):
    def test_closed_meshes_and_unit_normals(self):
        for part in (bow, cord, arrow):
            with self.subTest(part=part.__name__):
                v, n, c, f = part()
                mesh = Trimesh(v, f, process=False)
                self.assertTrue(mesh.is_watertight)
                self.assertTrue(mesh.is_winding_consistent)
                self.assertTrue(all(piece.volume > 0 for piece in mesh.split()))
                np.testing.assert_allclose(np.linalg.norm(n, axis=1), 1, atol=1e-6)
                self.assertEqual(c.shape, v.shape)
                self.assertTrue(((0 <= c) & (c <= 1)).all())

    def test_string_seats_are_centered_in_tapered_horn_tips(self):
        v = bow()[0]
        for sign in (-1, 1):
            # Two lateral vertices at the string seat span the original anchor.
            seat = v[np.isclose(v[:, 1], sign * TIP) & np.isclose(v[:, 2], -DEPTH)]
            self.assertEqual(len(seat), 2)
            np.testing.assert_allclose(seat.mean(0), [0, sign * TIP, -DEPTH], atol=1e-6)
            self.assertLess(np.ptp(seat[:, 0]), 0.0178)
        line = cord()[0]
        np.testing.assert_allclose([line[:, 1].min(), line[:, 1].max()], [0, 1.78])
        self.assertLessEqual(np.ptp(line[:, 0]) * 1.75, 0.005)

    def test_transitions_match_the_aim_and_release_keys(self):
        for action, suffix, reverse in [
            (UP, "Up", "TransitionLoweringBow"),
            (LEAN, "LeaningOut", "TransitionRaisingBowLeaningOut"),
        ]:
            path = offsets(action, 16)
            np.testing.assert_allclose(path, offsets(reverse, 16)[::-1])
            np.testing.assert_allclose(path[0], offsets(SHOT, 16)[0])
            np.testing.assert_allclose(path[-1], offsets(SHOT + suffix, 16)[0])
        np.testing.assert_allclose(offsets(LOAD, 16)[-1], offsets(UNLOAD, 16)[0])

    def test_unreachable_goal_preserves_segment_lengths(self):
        joints = np.array([[[0.0, 0, 0], [1, 1, 1], [1, 1, 10], [2, 1, 19]]])
        shift = np.array([[0, 1, 6.0]])
        rotations = reach(joints, shift)
        segments = np.diff(joints, axis=1)
        result = (rotations @ segments[..., None])[..., 0]
        np.testing.assert_allclose(
            np.linalg.norm(result, axis=2), np.linalg.norm(segments, axis=2)
        )
        remaining = shift - (result - segments).sum(1)
        self.assertLess(np.linalg.norm(remaining), np.linalg.norm(shift))

    @unittest.skipUnless(
        os.getenv("ARCHER_WEAPON"), "Requires close-up or sprite Archer GLB"
    )
    def test_arrow_clears_the_support_hand_and_riser_between_keys(self):
        actor, _ = subset(Path(os.environ["ARCHER_WEAPON"]), tuple(SOURCES))
        px = prop_scale(actor, "Archer00")
        found = set()
        for clip in actor.a.animations:
            if clip.name in SOURCES:
                with self.subTest(clip=clip.name):
                    tr = sample_tracks(actor, clip, tracks_for(actor, clip), 4)
                    world = world_matrices(actor, tr)
                    self.assertEqual(list(arrow_collisions(actor, world, px)), [])
                    found.add(clip.name)
        self.assertEqual(found, set(SOURCES))


if __name__ == "__main__":
    unittest.main()
