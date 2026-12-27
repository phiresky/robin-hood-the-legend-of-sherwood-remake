"""Refine a frozen humanoid pose sequence against all sixteen sprite views.

Use hook with repair_cast.refit. Each solve uses one sampled surface for every
key, linearizes skinning once, and applies the corrections to the local tracks.
"""

import numpy as np
from batches import height
from scipy.optimize import minimize
from scipy.spatial.transform import Rotation
from sequence_fit import descendants, masks, sample, silhouette_loss, smooth

SIDES = ("Right", "Left")
BONES = ("Hips", "Spine02", "Head") + tuple(
    s + b for s in SIDES for b in ("Arm", "ForeArm", "UpLeg", "Leg")
)
MARKERS = tuple(s + b for b in ("Hand", "Foot", "ToeBase") for s in SIDES) + (
    "Hips",
    "Spine",
    "RightShoulder",
    "LeftShoulder",
)
COUNT = 2650


def _world(actor, tr, n):
    return np.stack(
        [
            actor.transforms({key: v[i] for key, v in tr.items() if key[1] != "scale"})
            for i in range(n)
        ]
    )


def _surface(actor):
    """Barycentric vertex influences, grouped by joint in homogeneous coordinates."""
    if hasattr(actor, "_pixel_surface"):
        return actor._pixel_surface
    rng = np.random.default_rng(7441)
    tri, bc = sample(actor.v, actor.faces, rng, COUNT)
    lut = np.zeros((COUNT, len(actor.ids), 4), "f")
    np.add.at(
        lut,
        (np.arange(COUNT)[:, None, None], actor.j[tri]),
        (bc[:, :, None] * actor.w[tri])[:, :, :, None]
        * actor.coords[tri][:, :, None, :],
    )
    props = {}
    for node in actor.nodes:
        if node.mesh is None or node.mesh == 0:
            continue
        coords = []
        for prim in actor.a.meshes[node.mesh].primitives:
            v = actor.get(prim.attributes.POSITION)
            indices = actor.get(prim.indices).reshape(-1, 3)
            ids, b = sample(v, indices, rng, 128)
            coords.append(np.einsum("ij,ijk->ik", b, v[ids]))
        props[node.name] = np.vstack(coords)
    actor._pixel_surface = (np.ascontiguousarray(lut.reshape(COUNT, -1).T), props)
    return actor._pixel_surface


def _cross(arm):
    """Derivative of a point with respect to three world-axis rotations."""
    x, y, z = np.moveaxis(arm, -1, 0)
    zero = np.zeros_like(x)
    return np.stack((zero, -z, y, z, zero, -x, -y, x, zero), -1).reshape(
        *arm.shape[:-1], 3, 3
    )


def _linearize(actor, world, names, px, lut):
    n = len(world)
    sets = [set(descendants(actor, actor.names[name])) for name in names]
    pivots = world[:, [actor.names[name] for name in names]][:, :, :3, 3] * px
    skin = (world[:, actor.ids] @ actor.inv)[:, :, :3].astype("f") * px

    def projected(t):
        return (t.transpose(0, 2, 1, 3).reshape(n, 3, -1) @ lut).transpose(0, 2, 1)

    base = projected(skin)
    joint = np.array([actor.names[k] for k in MARKERS])
    pos = world[:, joint][:, :, :3, 3] * px
    size = 3 * (len(names) + 1)
    jac = np.empty((n, size, COUNT, 3), "f")
    contact = np.empty((n, size, len(joint), 3), "f")
    for j, group in enumerate(sets):
        rows = slice(j * 3, j * 3 + 3)
        included = np.isin(actor.ids, list(group))
        # Only the descendant portion of each blended vertex rotates.
        relative = skin.copy()
        relative[:, :, :, 3] -= pivots[:, j, None]
        relative[:, ~included] = 0
        jac[:, rows] = _cross(projected(relative)).transpose(0, 2, 1, 3)
        arm = (pos - pivots[:, j, None]) * np.isin(joint, list(group))[None, :, None]
        contact[:, rows] = _cross(arm).transpose(0, 2, 1, 3)
    jac[:, -3:] = contact[:, -3:] = np.eye(3)[:, None, :]
    return base, jac, pos, contact


def _attachments(actor, world, tr, props, px, pos):
    """Choose one translating anchor per rigid assembly at each key."""
    n = len(world)
    fore = world[:, [actor.names[s + "ForeArm"] for s in SIDES]][:, :, :3, 3] * px
    palms = pos[:, :2] - fore
    palms = pos[:, :2] + 1.8 * palms / np.maximum(
        np.linalg.norm(palms, axis=2, keepdims=True), 1e-6
    )
    points = {}
    anchors = {}
    holds = np.zeros((n, 2), bool)
    dual = np.zeros(n, bool)
    visible = {}
    for name, v in props.items():
        key = name, "translation"
        if key not in tr or name in ("StrawMat", "Discarded cape"):
            continue
        # Rigid weapons are scene roots. Their bind scale is zero when
        # hidden, so the skeleton's world matrices lose the prop rotation.
        node = actor.nodes[actor.names[name]]
        scales = tr.get((name, "scale"))
        if scales is None:
            scales = np.broadcast_to(node.scale or [1, 1, 1], (n, 3))
        shown = (np.abs(scales[:n]) > 1e-6).all(1)
        if not shown.any():
            continue
        rotation = tr.get((name, "rotation"))
        if rotation is None:
            rotation = np.broadcast_to(node.rotation or [0, 0, 0, 1], (n, 4))
        axes = Rotation.from_quat(rotation[:n]).as_matrix()
        cloud = (
            (v * scales[:n, None]) @ axes.transpose(0, 2, 1) + tr[key][:n, None]
        ) * px
        distances = np.linalg.norm(cloud[:, :, None] - palms[:, None], axis=-1).min(1)
        grip = distances.argmin(1)
        near = distances.min(1) < 4.0
        torso = (
            np.linalg.norm(cloud.mean(1)[:, None] - pos[:, 6:], axis=-1).argmin(1) + 6
        )
        if name in ("Scabbard", "Quiver"):
            anchor = np.full(n, 6 if name == "Scabbard" else 7)
        else:
            anchor = np.where(near, grip, torso)
            holds |= (distances < 4.0) & shown[:, None]
            dual |= (distances < 4.0).all(1) & shown
        visible[name] = shown
        anchors[name] = anchor
        points[name] = np.where(shown[:, None, None], cloud, 1e4).astype("f")
    # Keep strings, nocks and links together with the parent weapon.
    for name, previous in anchors.items():
        parent = None
        if name == "Chain" or name.startswith(("FlailLink", "FlailHead")):
            parent = "Flail"
        elif name == "Crossbow bolt":
            parent = "Crossbow"
        elif "string" in name.lower() or "arrow" in name.lower():
            parent = "Bow" if "Bow" in anchors else "Crossbow"
        if parent in anchors:
            anchors[name] = np.where(visible[parent], anchors[parent], previous)
    if "Sword" in anchors and "Scabbard" in anchors:
        distance = (
            np.linalg.norm(
                tr["Sword", "translation"][:n] - tr["Scabbard", "translation"][:n],
                axis=1,
            )
            * px
        )
        seated = (distance < 7) & visible["Scabbard"]
        anchors["Sword"][seated] = 6
    return points, anchors, holds, dual, visible


def _optimize(base, jac, contact, pos, holds, dual, images, loop, clip):
    n, p = jac.shape[:2]
    grounded = pos[:, 4:6, 1] < pos[:, 4:6, 1].min(0) + 1.4
    precision = np.full((n, 6), 12.0)
    precision[:, :2] += holds * 30
    precision[:, 2:4] += grounded * 64
    precision[:, 4:6] += grounded * 88
    if any(
        w in clip.name
        for w in ("Climbing", "Carried", "Carrying", "Lifting", "Strangling")
    ):
        precision[:, :2] += 110
    marker = contact[:, :, :6]
    relative = (contact[:, :, 0] - contact[:, :, 1]) * dual[:, None, None]
    # Precondition the stiff contact penalties so L-BFGS can also move the
    # torso in directions which leave the wrists and feet almost stationary.
    c = (marker * np.sqrt(precision[:, None, :, None])).reshape(n, p, -1)
    gram = c @ c.transpose(0, 2, 1) + 100 * (relative @ relative.transpose(0, 2, 1))
    gram += np.diag([8 / 0.08**2] * (p - 3) + [8 / 0.7**2] * 3)
    inverse = np.linalg.inv(np.linalg.cholesky(gram))
    end = np.ones(n)
    if not loop and n >= 3:
        end[[0, -1]] = 0 if clip.name.startswith("Transition") else 0.35
    if not loop and n < 3 and clip.name.startswith("Transition"):
        end[:] = 0.12
    transform = (inverse * end[:, None, None]).astype("f")
    mat = jac.reshape(n, p, -1)
    weights = np.full(base.shape[1], 0.26, "f")
    weights[:COUNT] = 0.55

    def objective(raw):
        v = raw.reshape(n, p)
        step = v[:, None, :].astype("f") @ transform
        shifted = base + (step @ mat).reshape(base.shape)
        energy, g = silhouette_loss(shifted, weights, images)
        grad = (mat @ g.reshape(n, -1, 1))[:, :, 0]
        penalty, deriv = smooth(v, loop)
        return energy + 0.5 * np.sum(v * v) + 1.2 * penalty, (
            (transform @ grad[:, :, None])[:, :, 0] + v + 1.2 * deriv
        ).ravel()

    result = minimize(
        objective,
        np.zeros(n * p),
        method="L-BFGS-B",
        jac=True,
        options={"maxiter": 9, "ftol": 1e-6},
    )
    if not np.isfinite(result.fun):
        raise ValueError(f"{clip.name}: invalid pose fit")
    return (result.x.reshape(n, 1, p) @ transform).reshape(n, -1, 3)


def hook(bank, clip, actor, tr, original):
    """Modify existing local rotations and rigid translations only."""
    if (
        not all(k in actor.names for k in MARKERS)
        or bank.startswith("Knight")
        or ("Hips", "translation") not in tr
    ):
        return
    n = len(clip.extras["frames"])
    loop = clip.extras["loop"]
    px = height(bank) / np.ptp(actor.v[:, 1])
    names = [name for name in BONES if (name, "rotation") in tr]
    lut, props = _surface(actor)
    world = _world(actor, tr, n)
    base, jac, pos, contact = _linearize(actor, world, names, px, lut)
    clouds, anchors, holds, dual, visible = _attachments(
        actor, world, tr, props, px, pos
    )
    if clouds:
        more = []
        for name, points in clouds.items():
            anchor = contact[np.arange(n), :, anchors[name], :]
            more.append(
                np.broadcast_to(
                    anchor[:, :, None, :], (n, jac.shape[1], points.shape[1], 3)
                )
            )
        jac = np.concatenate([jac, *more], axis=2)
        base = np.concatenate([base, *clouds.values()], axis=1)
    step = _optimize(
        base, jac, contact, pos, holds, dual, masks(bank, clip), loop, clip
    )
    # Limit large linearization errors with a common trust radius across keys.
    norm = np.linalg.norm(step, axis=2)
    grounded = pos[:, 4:6, 1] < pos[:, 4:6, 1].min(0) + 1.4
    drift = (step.reshape(n, 1, -1) @ contact.reshape(n, contact.shape[1], -1)).reshape(
        n, -1, 3
    )
    distance = np.linalg.norm(drift, axis=2)
    grip = np.linalg.norm(drift[:, 0] - drift[:, 1], axis=1)[dual].max(initial=0)
    step /= max(
        1.0,
        distance[:, :2][holds].max(initial=0) / 1.1,
        grip / 0.42,
        distance[:, 4:6][grounded].max(initial=0) / 0.68,
        norm[:, :-1].max(initial=0) / 0.145,
        norm[:, -1].max() / 1.45,
    )
    parent = {c: i for i, node in enumerate(actor.nodes) for c in node.children}
    corrections = {}
    for j, name in enumerate(names):
        axis = world[:, parent[actor.names[name]], :3, :3]
        corrections[name] = (
            np.linalg.solve(axis, step[:, j, :, None])[:, :, 0]
            * np.linalg.norm(axis[:, :, 0], axis=1)[:, None]
        )
    root = world[:, parent[actor.names["Hips"]], :3, :3]
    translation = np.linalg.solve(root, step[:, -1, :, None] / px)[:, :, 0]
    for name, rot in corrections.items():
        key = name, "rotation"
        tr[key][:n] = (
            Rotation.from_rotvec(rot) * Rotation.from_quat(original[key][:n])
        ).as_quat()
    tr["Hips", "translation"][:n] = original["Hips", "translation"][:n] + translation
    updated = _world(actor, tr, n)
    markers = [actor.names[k] for k in MARKERS]
    delta = updated[:, markers][:, :, :3, 3] - world[:, markers][:, :, :3, 3]
    for name, index in anchors.items():
        k = np.flatnonzero(visible[name])
        tr[name, "translation"][k] += delta[k, index[k]]
