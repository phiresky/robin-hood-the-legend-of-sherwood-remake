"""Check forest bow, hand and equipment contacts after export."""

import argparse
from pathlib import Path

import numpy as np

import forest_arrow as arrow
import forest_bow_path as path
from carryfit import subset
from forest_archery import ACTIONS, REST, SHOT
from forest_bow_path import ORDER as EQUIP_ORDER
from forest_bow_reaction import DEAD, DIE
from forest_load import LOAD, ORDER, UNLOAD
from forest_pull import ACTION as PULL
from forest_sling import quiver
from forest_wait import IDLE, fixed_quiver
from halberd import prop_scale
from hand_intersections import HandClearance, hand_mask
from mesh_contacts import intersects
from pixel_guard import forest_limb
from repair_cast import tracks_for
from skin import skin_frames
from sling_clearance import prop
from stock_playback import sample_tracks, world_matrices


def forward_motion(tip, axis, shown):
    """The last visible segment must not turn back toward the bow."""
    if not shown[0] or shown[-1] or np.any(shown[1:] & ~shown[:-1]):
        raise ValueError("Invalid arrow visibility during release")
    if np.any(np.diff(tip[shown] @ axis) <= 0):
        raise ValueError("Arrow reversed or stalled during release")


def loading_state(name, k, interval, *, pickup=False):
    """Report arrow visibility and contact with the string at a playback sample."""
    if name == LOAD:
        visible = k > interval if pickup else k >= 2 * interval
        return visible, k >= 4 * interval
    if name == UNLOAD:
        nocked = 2 * k <= interval if pickup else k == 0
        return k < 3 * interval, nocked
    raise ValueError(name)


def withdrawal(m, names, px, pose):
    arrow = m[names["ExtractionArrow"]]
    axis = arrow[:3, 1]
    if abs(np.linalg.norm(axis) - float(pose < 9)) > 1e-4:
        raise ValueError(f"Incorrect arrow visibility during extraction at {pose}")
    if 5 <= pose <= 8:
        d = arrow[:3, 3] - m[names["RightGrasp"], :3, 3]
        reach = np.interp(pose, [5, 7, 8], [0.24, 0.24, 0.04])
        return np.linalg.norm(d - axis * reach) * px
    return 0.0


def transfer_gaps(w, names, order, interval, px, articulated):
    """The earlier single-hand rig never lets go with the left hand."""
    p = np.minimum(np.arange(len(w)) / interval, len(order) - 1)
    phase = order.start + p * order.step
    if articulated:
        held, gaps = path.contacts(w, names, phase, px)
        return np.where(held, gaps, 0).max(axis=1)
    bow = w[:, names["Bow"]]
    center = (
        bow[:, :3, 3] * px + (bow[:, :3, :3] @ forest_limb(phase)[..., None])[..., 0]
    )
    glove = w[:, names["LeftGrasp"], :3, 3] * px
    return np.where(phase >= 2, np.linalg.norm(center - glove, axis=1), 0)


def check(
    src,
    samples=2,
    staff=False,
    extraction_only=False,
    transfer_only=False,
    draw_only=False,
    release_only=False,
    collapse_only=False,
):
    if samples < 1:
        raise ValueError("Expected positive sample count")
    if (
        sum((extraction_only, transfer_only, draw_only, release_only, collapse_only))
        > 1
    ):
        raise ValueError("Choose one audit")
    selected = ACTIONS | set(ORDER) | set(EQUIP_ORDER)
    if transfer_only:
        selected = set(EQUIP_ORDER) | {IDLE}
    elif draw_only:
        selected = {name for name in ACTIONS if not name.startswith(SHOT)} | set(ORDER)
    elif release_only:
        selected = {name for name in ACTIONS if name.startswith(SHOT)}
    elif collapse_only:
        selected = {DIE, DEAD}
    elif extraction_only:
        selected = {PULL}
    a, _ = subset(src, tuple(selected))
    px = prop_scale(a, src.stem)
    ids = hand_mask(a, "Right")
    clips = {c.name: c for c in a.a.animations}
    count = 0
    worst = np.zeros(6)
    mounted = "Quiver mount" in a.names
    arms = {}
    names = ACTIONS | set(ORDER) if mounted else ACTIONS
    if collapse_only:
        if not mounted or not selected.issubset(clips):
            raise ValueError("Expected the mounted quiver and both bow fall clips")
        names = selected
        staff = True
        arms = {side: HandClearance(a, side, forearm=True) for side in path.SIDES}
    elif draw_only or release_only:
        names = selected
        staff = True
        if not mounted or arrow.POINT not in a.names or arrow.NOCK not in a.names:
            raise ValueError("Expected the mounted quiver and articulated arrow")
        if release_only:
            arms = {side: HandClearance(a, side, forearm=True) for side in path.SIDES}
    elif transfer_only:
        names = selected
        staff = True
        if not mounted or not all(
            path.articulated(tracks_for(a, clips[n])) for n in EQUIP_ORDER
        ):
            raise ValueError("Expected the two-handed transfer and mounted quiver")
    elif extraction_only:
        if not mounted or clips[PULL].extras["actionDone"] != 9:
            raise ValueError("Check extraction rig and timing")
        names = {PULL}
        staff = True
        if arrow.NOCK in a.names:
            arms = {side: HandClearance(a, side, forearm=True) for side in path.SIDES}
    elif mounted and any(
        ("Quiver mount", "translation") in tracks_for(a, clips[n]) for n in EQUIP_ORDER
    ):
        names = names | set(EQUIP_ORDER)
    for name in sorted(names):
        c = clips[name]
        tr = tracks_for(a, c)
        w = world_matrices(a, sample_tracks(a, c, tr, samples))[:-1]
        if name.startswith(SHOT):
            if c.extras["actionDone"] != 1:
                raise ValueError(f"{name} release event moved")
            A = w[:, a.names["ExtractionArrow"]]
            forward_motion(
                A[:, :3, 3], A[0, :3, 1], np.linalg.norm(A[:, :3, 1], axis=1) > 0.01
            )
        order = EQUIP_ORDER.get(name, ORDER.get(name))
        if name == PULL:
            order = range(10)
            embedded = True
        if order is not None:
            if (len(tr["Bow", "rotation"]) - 2) % (len(order) - 1):
                raise ValueError("Unequal transition sample counts")
            interval = samples * ((len(tr["Bow", "rotation"]) - 2) // (len(order) - 1))
            if interval < samples:
                raise ValueError("Missing transition keys")
        equip = name in EQUIP_ORDER or name == IDLE
        pickup = (arrow.NOCK, "rotation") in tr
        legacy = name in EQUIP_ORDER and not path.articulated(tr)
        if name in EQUIP_ORDER:
            contacts = transfer_gaps(w, a.names, order, interval, px, not legacy)
        elif name == IDLE:
            if np.any(~w[:, a.names["Bow"], :3, :3].any(axis=(1, 2))):
                raise ValueError("Missing stowed bow")
            contacts = np.zeros(len(w))
        for k, (m, skin) in enumerate(zip(w, skin_frames(a, w, px), strict=True)):
            for side, arm in arms.items():
                face = arm.first(skin, m)
                if face is not None:
                    raise ValueError(
                        f"{name} sample {k} {side} arm crosses body face {face}"
                    )
            errors = np.zeros(6)
            B = m[a.names["Bow"]]
            grip = B[:3, 3] * px
            errors[0] = np.linalg.norm(grip - m[a.names["LeftGrasp"], :3, 3] * px)
            nocks = []
            for sign, node in ((1, "Top string"), (-1, "Bottom string")):
                tip = grip + sign * 21.42 * B[:3, 1] - 8.19 * B[:3, 2]
                mat = m[a.names[node]]
                errors[1] = max(errors[1], np.linalg.norm(tip - mat[:3, 3] * px))
                nocks.append(mat[:3, 3] * px + 63 * mat[:3, 1])
            errors[2] = np.linalg.norm(nocks[0] - nocks[1])
            if staff and intersects(
                *prop(a, m, "Staff", px), m[a.names["Staff"], :3, :3], skin, a.faces
            ):
                raise ValueError(f"{name} sample {k} staff intersects body")
            if mounted:
                q, f = quiver(a, m, px)
                axes = np.linalg.svd(q - q.mean(0), full_matrices=False)[2].T
                fixed = f
                if (equip and not legacy) or pickup or collapse_only:
                    fixed, gap = fixed_quiver(q, f, skin)
                    if gap >= 0.0001:
                        raise ValueError(f"{name} sample {k} detached quiver stud")
                if intersects(q, fixed, axes, skin, a.faces) or intersects(
                    q, f, axes, *prop(a, m, "Staff", px)
                ):
                    raise ValueError(f"{name} sample {k} intersects quiver")
            nocked = not name.startswith(SHOT) or k == 0
            if collapse_only:
                nocked = False
                if m[a.names[arrow.ARROW], :3, :3].any():
                    raise ValueError(f"{name} sample {k} exposed arrow during fall")
            elif equip:
                nocked = False
                errors[0] = contacts[k]
                if m[a.names["ExtractionArrow"], :3, :3].any():
                    raise ValueError(f"{name} sample {k} exposed arrow before loading")
            if name in ORDER:
                shown, nocked = loading_state(name, k, interval, pickup=pickup)
                A = m[a.names["ExtractionArrow"]]
                if bool(A[:3, :3].any()) != shown:
                    raise ValueError(f"{name} sample {k} arrow visibility")
                if shown:
                    tail = (A[:3, 3] - 0.54 * A[:3, 1]) * px
                    errors[4] = np.linalg.norm(skin[ids] - tail, axis=1).min()
                    if pickup:
                        grasp = m[a.names["RightGrasp"], :3, 3] * px
                        if np.linalg.norm(grasp - tail) > 0.03:
                            raise ValueError(f"{name} sample {k} lost the arrow")
            if name == PULL:
                nocked = False
                errors[3] = withdrawal(m, a.names, px, k / interval)
            if nocked:
                A = m[a.names["ExtractionArrow"]]
                tail = A[:3, 3] * px - 0.54 * A[:3, 1] * px
                errors[3] = np.linalg.norm(nocks[0] - tail)
                errors[4] = np.linalg.norm(skin[ids] - tail, axis=1).min()
                shaft = A[:3, 3] * px - tail
                u = (grip + B[:3, :3] @ REST - tail) @ shaft / max(1e-8, shaft @ shaft)
                errors[5] = np.linalg.norm(
                    grip + B[:3, :3] @ REST - tail - np.clip(u, 0, 1) * shaft
                )
            if not np.all(
                errors
                <= [
                    0.09 if legacy else 0.02,
                    0.09 if legacy else 0.02,
                    0.20 if legacy else 0.08,
                    0.02,
                    0.80 if name in ORDER else 0.65,
                    0.02,
                ]
            ):
                raise ValueError(f"{name} sample {k} equipment gaps {errors}")
            worst = np.maximum(worst, errors)
            for node in ("Bow", "Top string", "Bottom string", "ExtractionArrow"):
                if not m[a.names[node], :3, :3].any():
                    continue
                args = (
                    arrow.geometry(a, m, px)
                    if node == arrow.ARROW
                    else prop(a, m, node, px)
                )
                axes = m[a.names[node], :3, :3]
                crossing = intersects(*args, axes, skin, a.faces)
                if name == PULL and node == "ExtractionArrow":
                    # The point touching the sleeve can mask a second crossing
                    # at the fingers until the shaft clears the shoulder.
                    hand = arms.get("Right")
                    if hand is not None and intersects(
                        *args, axes, skin[hand.vertices], hand.glove
                    ):
                        raise ValueError(f"Arrow crossed the pulling hand at {k}")
                    if (crossing and (not embedded or k >= 6 * interval)) or (
                        not crossing and k <= 5 * interval
                    ):
                        raise ValueError(f"Incorrect withdrawal at {k}")
                    embedded = crossing
                    for cord in ("Top string", "Bottom string"):
                        if intersects(*args, axes, *prop(a, m, cord, px)):
                            raise ValueError(f"Arrow crossed {cord} at {k}")
                elif crossing:
                    raise ValueError(f"{name} sample {k} body intersects {node}")
                if (equip or staff) and (
                    (
                        mounted
                        and (node != "ExtractionArrow" or name not in ORDER or pickup)
                        and intersects(*args, axes, q, f)
                    )
                    or intersects(*args, axes, *prop(a, m, "Staff", px))
                ):
                    raise ValueError(f"{name} sample {k} gear intersects {node}")
                if node == "ExtractionArrow" and intersects(
                    *args, axes, *prop(a, m, "Bow", px)
                ):
                    raise ValueError(f"{name} sample {k} shaft intersects bow")
            count += 1
    return count, worst


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("src", type=Path)
    p.add_argument("--samples", type=int, default=2)
    p.add_argument("--staff", action="store_true")
    p.add_argument("--extraction-only", action="store_true")
    p.add_argument("--transfer-only", action="store_true")
    p.add_argument("--draw-only", action="store_true")
    p.add_argument("--release-only", action="store_true")
    p.add_argument("--collapse-only", action="store_true")
    count, worst = check(**vars(p.parse_args()))
    print(
        count,
        "poses, maximum grip, tip, string join, arrow, fingertip and rest errors",
        worst,
    )
