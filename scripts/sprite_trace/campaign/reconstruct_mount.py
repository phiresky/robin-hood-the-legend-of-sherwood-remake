"""Refine the mounted knight's caparison, bridle and dismount in a combined skin."""

from pathlib import Path

import numpy as np
from carryfit import subset
from repair_cast import append_track, save, validate
from scipy.spatial.transform import Rotation
from warhorse import LIMBS, leg_ik


def smooth(x):
    u = np.clip(x, 0, 1)
    return u * u * (3 - 2 * u)


def shape(points):
    # The scanned mount looks slightly to its right. Centre the muzzle on
    # the poll so the bit and both cheek pieces follow the jaw on turns.
    x, y, z = points.T
    head = smooth((z - 0.32) / 0.54) * smooth((y - 0.63) / 0.25)
    legs = smooth((0.63 - y) / 0.35) * smooth((z + 0.74) / 0.05) * smooth(abs(x) / 0.08)
    legs *= smooth(abs(z) / 0.18)
    side = np.sign(x)
    fore = z > 0
    joint = np.where(fore, 0.106, 0.134)
    ankle = np.where(fore, 0.33, -0.502) + side * 0.069
    neck = smooth((z - 0.09) / 0.34) * smooth((y - 0.62) / 0.29)
    cloth = (
        smooth((y - 0.49) / 0.20)
        * smooth((1.08 - y) / 0.17)
        * smooth((0.75 - abs(z)) / 0.24)
    )
    return np.column_stack(
        (
            x * (1 + 0.11 * cloth + 0.09 * neck)
            + head * 0.115
            + legs * 0.38 * (x - side * joint),
            y + 0.135 * neck * (y - 1.10) - 0.059 * cloth,
            z + 0.055 * head + legs * 0.27 * (z - ankle),
        )
    )


def geometry(actor, doc, data):
    primitive = actor.a.meshes[0].primitives[0]

    def write(index, array):
        acc = doc["accessors"][index]
        view = doc["bufferViews"][acc["bufferView"]]
        start = view.get("byteOffset", 0) + acc.get("byteOffset", 0)
        if array.nbytes > view["byteLength"] or not np.isfinite(array).all():
            raise ValueError("Malformed mount geometry")
        data[start : start + array.nbytes] = array.tobytes()
        acc.update(
            count=len(array),
            min=np.atleast_1d(array.min(0)).tolist(),
            max=np.atleast_1d(array.max(0)).tolist(),
        )

    # Each strap has six cross sections, hence only five connections.
    # The surplus cylinders jump across to the next strap and weapon.
    names = [actor.nodes[j].name for j in actor.ids]
    first = names.index("Rein-1_0")
    start = np.flatnonzero(actor.j[:, 0] == first)[0]
    rings = np.arange(start, start + 12 * 14).reshape(2, 6, 14)
    if not np.all(
        np.sort(actor.j[rings, 0], axis=2)
        == first + np.arange(12).reshape(2, 6, 1) + np.repeat([0, 1], 7)
    ):
        raise ValueError("Unexpected bridle topology")
    keep = ~np.isin(actor.faces, rings[:, 5]).any(1)
    write(primitive.indices, actor.faces[keep].flatten())
    v = actor.v.copy()
    v[rings[:, :5]] *= 1.65
    horse = actor.j[:, 0] < names.index("Hips")
    points = v[horse].astype(float)
    v[horse] = shape(points)
    grad = np.stack(
        [(shape(points + d) - shape(points - d)) / 2e-5 for d in np.eye(3) * 1e-5], 1
    )
    normals = actor.get(primitive.attributes.NORMAL).copy()
    n = np.linalg.solve(grad, normals[horse, :, None])[:, :, 0]
    normals[horse] = n / np.linalg.norm(n, axis=1, keepdims=True)
    write(primitive.attributes.POSITION, v)
    write(primitive.attributes.NORMAL, normals)
    # A strip along the underside of the raised tail was following the
    # hind legs. Blend the full cross-section into the dock.
    x, y, z = actor.v.T
    hair = horse & (abs(x) < 0.096) & (z < -0.703) & (y < 0.744)
    tip = smooth((0.8 - y[hair]) / 0.32)
    attrs = primitive.attributes
    joints = actor.get(attrs.JOINTS_0).copy()
    weights = actor.get(attrs.WEIGHTS_0).copy()
    joints[hair] = [names.index("Tail"), names.index("TailTip"), 0, 0]
    weights[hair] = np.column_stack((1 - tip, tip, tip * 0, tip * 0))
    joints[weights == 0] = 0
    write(attrs.JOINTS_0, joints)
    write(attrs.WEIGHTS_0, weights)
    return int((~keep).sum())


def unit(v):
    return v / max(1e-9, np.linalg.norm(v))


def refine(actor, tracks, action, k):
    pose = {key: values[k] for key, values in tracks.items()}
    node = actor.names
    world = actor.transforms(pose)

    def p(name):
        return world[node[name], :3, 3]

    def r(name):
        return world[node[name], :3, :3]

    changed = {}

    def adjust(name, angle):
        changed[name, "rotation"] = (
            Rotation.from_quat(pose[name, "rotation"])
            * Rotation.from_rotvec([angle, 0, 0])
        ).as_quat()

    # Relax the tail toward the hocks at rest. In a gallop the dock lifts
    # while the long hair trails behind, following the stride.
    run = "Running" in action or "Charging" in action
    if action.startswith(("Walking", "Running", "Dying", "TransitionCharging")):
        # Preserve the measured stance contacts. Recover carpal flexion
        # during flight, especially at the top of a rear.
        for limb in LIMBS:
            front = "Fore" in limb
            shin, foot, hoof = [limb + s for s in ("Cannon", "Pastern", "Hoof")]
            lift = smooth((p(hoof)[1] - 0.015) / 0.10)
            if lift == 0:
                continue
            rear = smooth((p(hoof)[1] - 0.18) / 0.36) if front else 0
            offset = np.array([0, (0.093 if run else 0.043) * lift + 0.20 * rear, 0])
            offset += unit(r("Barrel")[:, 2] * [1, 0, 1]) * (0.36 * rear)
            if not front and run:
                offset[2] += 0.12 * lift * smooth((-p(hoof)[2] - 0.60) / 0.4)
            bones = [
                -actor.inv[actor.ids.index(node[b]), :3, 3] for b in (limb, shin, foot)
            ]
            a, b, c = bones
            origin = p("Barrel") + r("Barrel") @ (a - [0, 1, 0])
            ankle = p(foot) + offset
            (root, upper), (knee, lower) = leg_ik(a, b, c, origin, ankle, front)
            for name, parent, base, pos, axis in (
                (limb, r("Barrel"), p("Barrel"), root, upper),
                (shin, upper, root, knee, lower),
                (foot, lower, knee, ankle, r(foot)),
            ):
                changed[name, "translation"] = parent.T @ (pos - base)
                changed[name, "rotation"] = Rotation.from_matrix(
                    parent.T @ axis
                ).as_quat()
    adjust("Tail", -0.18 if run else -0.34)
    adjust("TailTip", -0.14 if run else -0.22)
    drop = smooth((abs(pose["Hips", "translation"][0]) - 0.08) / 0.53)
    if "Dead" in action:
        adjust("Neck", -0.44)
        adjust("Poll", -0.12)
    elif action.startswith("Dying"):
        adjust("Neck", 0.44 * np.exp(-(((k - 12) / 1.8) ** 2)))
    if drop:
        # Draw up the knees as the rider rolls off the saddle.
        for side, angle in (("Left", 0.91), ("Right", 0.76)):
            adjust(side + "UpLeg", -angle * drop)
            adjust(side + "Leg", 1.73 * angle * drop)
            adjust(side + "Foot", -0.62 * angle * drop)
        changed["Hips", "translation"] = (
            pose["Hips", "translation"]
            + r("Barrel").T @ np.array([0.093, 0, -0.076]) * drop
        )
    world = actor.transforms(pose | changed)
    # Continue the flail from the last held position through the fall.
    # A direct switch to the ground pose makes it travel a full metre
    # within a single key. Keep the chain pivot on the handle throughout.
    if action.startswith("Dying") and 11 <= k <= 14:
        held = actor.transforms({key: v[10] for key, v in tracks.items()})
        t = (k - 10) / 5
        for name, parent in (("Handle", "RightHand"), ("Chain", "Handle")):
            start = Rotation.from_matrix(held[node[name], :3, :3])
            end = Rotation.from_matrix(r(name))
            axis = (start * ((start.inv() * end) ** t)).as_matrix()
            if name == "Handle":
                pos = held[node[name], :3, 3] * (1 - t) + p(name) * t
                pos[1] += 0.76 * t * (1 - t)
                changed[name, "translation"] = r(parent).T @ (pos - p(parent))
                handle_axis = axis
            base = r(parent) if name == "Handle" else handle_axis
            changed[name, "rotation"] = Rotation.from_matrix(base.T @ axis).as_quat()
    anchor = p("Barrel") + r("Barrel") @ np.array([0, 0.058, 0.164])
    release = smooth((abs(pose["Hips", "translation"][0]) - 0.14) / 0.23)
    hand = p("Rein1_5") * (1 - release) + anchor * release
    for side in (-1, 1):
        nose = p("Poll") + r("Poll") @ np.array([0.063 * side, -0.232, 0.196])

        def curve(t, nose=nose, side=side):
            return (
                nose * (1 - t)
                + hand * t
                + np.sin(np.pi * t) * np.array([side * 0.137, -0.094, 0])
            )

        for i in range(6):
            name = f"Rein{side}_{i}"
            t = i / 5
            z = unit(curve(t + 0.001) - curve(t - 0.001))
            x = unit(np.cross([0, 1, 0], z))
            basis = np.column_stack((x, np.cross(z, x), z))
            changed[name, "translation"] = r("Barrel").T @ (curve(t) - p("Barrel"))
            changed[name, "rotation"] = Rotation.from_matrix(
                r("Barrel").T @ basis
            ).as_quat()
    return changed


def prepare(bank, src, dest):
    if bank not in ("Knight01", "Knight02", "Knight03"):
        raise ValueError(bank)
    actor, doc = subset(Path(src), ())
    data = bytearray(actor.data)
    removed = geometry(actor, doc, data)
    count = 0
    for clip in doc["animations"]:
        tracks = {
            (actor.nodes[c["target"]["node"]].name, c["target"]["path"]): actor.get(
                clip["samplers"][c["sampler"]]["output"]
            )
            for c in clip["channels"]
        }
        n = len(clip["extras"]["frames"])
        count += n
        updates = {}
        for k in range(n):
            for key, val in refine(actor, tracks, clip["name"], k).items():
                if key not in updates:
                    updates[key] = tracks[key].copy()
                updates[key][k] = val
        for (name, kind), values in updates.items():
            track = validate(values, kind, n, clip["extras"]["loop"])
            append_track(doc, data, clip, (actor.names[name], kind), track)
            if clip["name"] == "WaitingUpright":
                doc["nodes"][actor.names[name]][kind] = track[0].tolist()
    save(Path(dest), doc, data)
    return {"bank": bank, "frames": count, "removed_faces": removed}
