"""Playback checks shared by Little John's staff animation tests."""

import numpy as np
from scipy.spatial import ConvexHull
from scipy.spatial.transform import Rotation

from carryfit import subset
from forest_flight import center_of_mass
from guard_restore_playback import read_tracks
from hand_intersections import HandClearance
from john_gait import SIDES, SOLES
from john_restore_playback import geometry
from leg_posture import orientation
from mesh_contacts import intersects
from skin import skin_frames
from sling_clearance import prop
from sprite_clock import game_keys


def check_source(case, path, changed):
    old, doc = subset(path, ())
    case.assertEqual([c["name"] for c in doc["animations"]], list(case.clips))
    for key in ("v", "faces", "j", "w", "inv"):
        np.testing.assert_array_equal(getattr(old, key), getattr(case.actor, key))
    for before in doc["animations"]:
        name = before["name"]
        after = case.clips[name]
        case.assertEqual(before["extras"], after["extras"], name)
        times, src, mode = read_tracks(old, before)
        t, tr, m = read_tracks(case.actor, after)
        if name in changed:
            np.testing.assert_array_equal(
                times[game_keys(before["extras"], times)],
                t[game_keys(after["extras"], t)],
            )
            continue
        np.testing.assert_array_equal(times, t)
        case.assertEqual(m, mode)
        case.assertEqual(src.keys(), tr.keys())
        for key in tr:
            np.testing.assert_array_equal(src[key], tr[key], err_msg=f"{name} {key}")


def check_grip(case, w, side):
    a = case.actor
    hand = w[:, a.names[side + "Hand"]]
    shaft = w[:, a.names["Staff"]]
    center, axis = geometry(a, side)
    direction = orientation(shaft)[:, :, 1]
    relative = (hand[:, :3, 3] - shaft[:, :3, 3]) * case.px + orientation(hand) @ center
    station = (relative * direction).sum(1)
    radial = relative - station[:, None] * direction
    case.assertLess(np.linalg.norm(radial, axis=-1).max(), 0.025)
    case.assertLess(
        np.linalg.norm(orientation(hand) @ axis - direction, axis=-1).max(), 0.002
    )
    return station


def check_ankles(case, w, *, stationary):
    a = case.actor
    bind = a.transforms()
    for side in SIDES:
        f = a.names[side + "Foot"]
        foot = w[:, f]
        if stationary:
            case.assertLess(np.ptp(foot[:, :3, 3], axis=0).max() * case.px, 0.01)
        level = Rotation.from_rotvec(SOLES[side]).as_matrix()
        sole = orientation(foot) @ (level @ orientation(bind[f])).T
        shin = w[:, a.names[side + "Leg"], :3, 3] - foot[:, :3, 3]
        local = np.einsum("nji,nj->ni", sole, shin)
        pitch = np.arctan2(local[:, 2], local[:, 1])
        roll = np.arctan2(local[:, 0], np.linalg.norm(local[:, 1:], axis=1))
        case.assertLess(np.rad2deg(np.abs(pitch).max()), 35, side)
        case.assertLess(np.rad2deg(np.abs(roll).max()), 15, side)


def check_clearance(case, w, support, planted=None):
    a = case.actor
    hands = [HandClearance(a, side, forearm=True) for side in SIDES]
    shaft = w[:, a.names["Staff"]]
    for k, body in enumerate(skin_frames(a, w, case.px)):
        with case.subTest(sample=k):
            support(k, body)
            staff, faces = prop(a, w[k], "Staff", case.px)
            low = staff[:, 1].min()
            case.assertGreaterEqual(low, -0.001)
            if planted is not None and planted[0] <= k <= planted[1]:
                case.assertLess(low, 0.001)
            case.assertFalse(
                intersects(staff, faces, orientation(shaft[k]), body, a.faces)
            )
            for hand in hands:
                case.assertIsNone(hand.first(body, w[k]))


def check_stance(case, w, planted=None):
    """Check the soles, estimated balance and actual triangles between keys."""
    check_ankles(case, w, stationary=True)
    center = (
        center_of_mass(case.actor, w, bow=False, quiver=False, hand="Curl2") * case.px
    )

    def support(k, body):
        case.assertAlmostEqual(body[:, 1].min(), 0, delta=0.01)
        ground = body[body[:, 1] < 0.35][:, [0, 2]]
        edges = ConvexHull(ground).equations
        case.assertLess((edges[:, :2] @ center[k, [0, 2]] + edges[:, 2]).max(), 0)

    check_clearance(case, w, support, planted)
