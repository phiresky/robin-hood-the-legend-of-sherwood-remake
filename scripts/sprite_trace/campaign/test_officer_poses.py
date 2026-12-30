"""Regression tests for the officer animation pass, independent of game assets."""

import unittest
from unittest.mock import patch

import numpy as np
from scipy.spatial.transform import Rotation

from officer_gear import apply_mount, guard_seat, schedule
from officer_grip import brace
from officer_playback import intermediates
from officer_poses import FALL, aliases, bounded_turn, mirror, recover


def clip(name, n):
    return {
        "name": name,
        "extras": {"frames": list(range(n)), "loop": False, "actionId": name},
    }


def tracks(n):
    return {
        (node, kind): np.tile(default, (n + 1, 1))
        for node in ("Scabbard", "Sword")
        for kind, default in [
            ("scale", [1.0, 1.0, 1.0]),
            ("translation", [0.0, 0.0, 0.0]),
            ("rotation", [0.0, 0.0, 0.0, 1.0]),
        ]
    }


class TestOfficers(unittest.TestCase):
    def test_draw_charge_and_reverse_agree_on_contact(self):
        draw = clip("TransitionRaisingSword", 8)
        reverse = clip("TransitionLoweringSword", 8)
        charge = clip("TransitionCharging", 10)
        index = [0, 0, 0, 0, 1, 3, 4, 5, 6, 7]
        for rule in (
            guard_seat,
            brace,
            lambda c: schedule(c, tracks(len(c["extras"]["frames"]))),
        ):
            expected = rule(draw)
            np.testing.assert_array_equal(rule(reverse), expected[::-1])
            charged = expected[index]
            if rule is brace:
                # The left arm swings freely in the four running poses.
                charged[:4] = 0.0
            np.testing.assert_array_equal(rule(charge), charged)
        np.testing.assert_array_equal(
            schedule(draw, tracks(8)), [0, 0.13, 1, 1, 1, 1, 1, 1]
        )
        np.testing.assert_array_equal(
            guard_seat(draw), [3.62] * 3 + [6.0, 9.0, 0.0, 0.0, 0.0]
        )

    def test_stowed_sword_follows_case_without_resurrecting_hidden_keys(self):
        draw = clip("TransitionRaisingSword", 8)
        tr = tracks(8)
        tr["Sword", "scale"][0] = 0
        start = np.arange(27).reshape(9, 3)
        basis = Rotation.from_euler("Z", np.arange(9)[:, None] * 0.3).as_matrix()
        seat = np.append(guard_seat(draw), 0)
        with patch("officer_gear.mount", return_value=(start, basis, seat)):
            apply_mount(None, 20.0, draw, tr, None, None)
        np.testing.assert_allclose(
            tr["Sword", "translation"][:5] * 20,
            start[:5] + basis[:5, :, 1] * seat[:5, None],
        )
        q = Rotation.from_quat(tr["Sword", "rotation"]).as_matrix()
        np.testing.assert_allclose(q[:5, :, 1], -basis[:5, :, 1], atol=1.0e-7)
        np.testing.assert_array_equal(tr["Sword", "scale"][0], [0.0, 0.0, 0.0])
        np.testing.assert_array_equal(tr["Sword", "translation"][5:], 0)

    def test_unarmed_pose_keeps_existing_clock_and_tracks(self):
        tr = tracks(2)
        tr["Sword", "scale"][:] = 0.0
        times = np.array([0.0, 0.07, 0.2])
        clock, values = intermediates(
            None, 20.0, clip("WaitingSword", 2), tr, times, {}
        )
        self.assertIs(clock, times)
        self.assertIs(values, tr)

    def test_falling_sword_passes_over_the_face_before_landing(self):
        tr = tracks(7)
        recover(tr, clip("FallingBackSword", 7), 32.0)
        p = tr["Sword", "translation"][:-1] * 32.0
        q = Rotation.from_quat(tr["Sword", "rotation"][:-1]).as_matrix()
        end = p + q[:, :, 1] * tr["Sword", "scale"][:-1, 1:2] * 27.6
        np.testing.assert_allclose(p, FALL[:, :3])
        np.testing.assert_allclose(end, FALL[:, 3:])
        self.assertGreater(end[1, 1], 60.0)
        self.assertLess(end[-1, 1], 13.0)

    def test_repeated_key_requires_all_sixteen_offsets(self):
        def images(root, bank, act):
            anchor = 1 if act == "DifferentAnchor" else 0
            return [[["pose.png", anchor if i == 15 else 0, 7]] for i in range(16)]

        with patch("officer_poses.embedded_frames", side_effect=images):
            links = list(
                aliases(
                    "Officer02",
                    {
                        "animations": [
                            clip(name, 1)
                            for name in ("Stop", "DifferentAnchor", "WaitingSword")
                        ]
                    },
                )
            )
        self.assertEqual(links, [(("WaitingSword", 0), [("Stop", 0)])])
        source = tracks(1)
        source["RightCurl1", "rotation"] = Rotation.from_euler(
            "X", [[0.7], [0.1]]
        ).as_quat()
        target = tracks(1)
        mirror({"WaitingSword": source, "Stop": target}, links)
        np.testing.assert_allclose(
            target["RightCurl1", "rotation"][0], source["RightCurl1", "rotation"][0]
        )
        np.testing.assert_array_equal(
            target["RightCurl1", "rotation"][1], [0.0, 0.0, 0.0, 1.0]
        )

    def test_bounded_spine_does_not_wrap(self):
        m = Rotation.from_euler("Y", [[0], [0]], degrees=True).as_matrix()
        t = Rotation.from_euler("Y", [[170.0], [-35.0]], degrees=True).as_matrix()
        out = bounded_turn(m, t, angle=86)
        np.testing.assert_allclose(
            Rotation.from_matrix(out).as_rotvec(degrees=True)[:, 1], [86.0, -35.0]
        )


if __name__ == "__main__":
    unittest.main()
