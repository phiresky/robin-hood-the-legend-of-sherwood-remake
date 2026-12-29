"""Check the head and cloth controls without requiring a campaign GLB."""

import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np
from scipy.spatial.transform import Rotation

import tuck_restore_posture as posture


def pose(count):
    names = ["Hips", "neck", "Head", "headfront", "head_end"]
    for side in ("Left", "Right"):
        names.extend(side + joint for joint in ["UpLeg", "Leg", "Foot", "Hem1", "Hem2"])
    ids = {n: i for i, n in enumerate(names)}
    bind = np.tile(np.eye(4), (len(ids), 1, 1))
    bind[0, :3, 3] = [0, 25.49, 2.6]
    bind[1:5, :3, 3] = [[0, 38, 1], [0, 40, 1], [0, 41, 5], [0, 44, 2]]
    for side, sign in (("Left", 1), ("Right", -1)):
        for bone, y in (
            ("UpLeg", 22),
            ("Leg", 14),
            ("Foot", 3),
            ("Hem1", 10),
            ("Hem2", 7),
        ):
            bind[ids[side + bone], :3, 3] = [sign * 6, y, 0]
    return SimpleNamespace(names=ids, transforms=lambda: bind), np.tile(
        bind, (count, 1, 1, 1)
    )


def pitch(deg):
    return Rotation.from_euler(
        "x", np.asarray(deg)[..., None], degrees=True
    ).as_matrix()


@patch.object(posture, "px", return_value=1)
class PostureTests(unittest.TestCase):
    def test_levels_neutral_gaze_preserving_nods_and_deliberate_poses(self, _):
        a, w = pose(7)
        h = a.names["Head"]
        w[:, h, :3, :3] = pitch([-32, -29, -32, -32, -32, -32, 7])
        w[4, a.names["Hips"], 1, 3] = 11
        spans = {
            "WaitingUpright": slice(0, 2),
            "Eating": slice(2, 3),
            "WaitingSword": slice(3, 4),
            "WalkingCrouched": slice(4, 5),
            "Dying": slice(5, 6),
            "WalkingUpright": slice(6, 7),
        }
        result, correction, _ = posture.control(a, w, spans)
        tilt = np.degrees(np.arcsin(result[:, h, 1, 2]))
        self.assertTrue(8 < tilt[1] < tilt[0] < 10)
        np.testing.assert_array_equal(result[2:, h], w[2:, h])
        np.testing.assert_array_equal(correction[2:], 0)
        np.testing.assert_array_equal(result[:, 0], w[:, 0])

    def test_hem_absorbs_more_of_a_forward_kick_and_lifts_at_the_back(self, _):
        a, w = pose(3)
        j = a.names["LeftHem2"]
        w[:, j, :3, :3] = pitch([70, 70, -70])
        result = posture.fabric(a, w, np.array([0, 1, 1]))
        rot = Rotation.from_matrix(result[:, j, :3, :3]).as_rotvec()
        angle = np.degrees(rot[:, 0])
        self.assertTrue(0 < abs(angle[2]) < angle[1] < angle[0])
        np.testing.assert_allclose(result[0], w[0], atol=1.0e-10)
        for node in ("LeftFoot", "RightFoot", "LeftLeg", "RightLeg"):
            np.testing.assert_array_equal(result[:, a.names[node]], w[:, a.names[node]])

    def test_ladder_contacts_and_low_crouch_are_unmodified(self, _):
        a, w = pose(3)
        w[2, a.names["Hips"], 1, 3] = 13
        w[:, a.names["RightHem1"], :3, :3] = pitch(63)
        spans = {
            "ClimbingLadderDown": slice(0, 1),
            "TransitionClimbingLadderUpWaitingCrouched": slice(1, 2),
            "WalkingCrouched": slice(2, 3),
        }
        out, _, weight = posture.control(a, w, spans)
        np.testing.assert_array_equal(weight, 0)
        np.testing.assert_allclose(out, w, atol=1.0e-10)

    def test_requires_an_independent_tuck_output(self, _):
        src = Path("Friar Tuck.glb")
        with self.assertRaisesRegex(ValueError, "separate"):
            posture.build(src, src)
        with self.assertRaisesRegex(ValueError, "Friar Tuck"):
            posture.build(src, Path("changed.glb"))


if __name__ == "__main__":
    unittest.main()
