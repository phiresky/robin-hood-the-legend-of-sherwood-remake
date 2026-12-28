"""Fit forest Robin's stowed bow to the staff-ready and parry sprites."""

import argparse
from pathlib import Path

import numpy as np
from scipy.ndimage import (
    binary_opening,
    distance_transform_edt,
    gaussian_filter,
    map_coordinates,
)
from scipy.optimize import minimize
from scipy.spatial import cKDTree
from scipy.spatial.transform import Rotation

from carryfit import subset
from halberd import prop_scale
from reconstruct_bow import _axes, _initialize, _put
from reconstruct_score import _reference
from repair_cast import refit, tracks_for
from sequence_fit import cameras
from stock_fit import lookup
from stock_playback import world_matrices

ACTIONS = {
    "WaitingSword",
    "WalkingSword",
    "WalkingBackwardsSword",
    "StrafingRightSword",
    "StrafingLeftSword",
    "ParryingSword",
    "TransitionWaitingSwordParryingSword",
    "TransitionParryingSwordWaitingSword",
}
HALF = 19.85
DEPTH = 10.3
STRINGS = ((1, "Top string"), (-1, "Bottom string"))


def distancefield(v, f):
    """Sample signed clearance from the deformed body, including its interior."""
    from vtkmodules.util.numpy_support import (
        numpy_to_vtk,
        numpy_to_vtkIdTypeArray,
        vtk_to_numpy,
    )
    from vtkmodules.vtkCommonCore import vtkPoints
    from vtkmodules.vtkCommonDataModel import vtkCellArray, vtkPolyData
    from vtkmodules.vtkImagingStencil import (
        vtkImageStencilToImage,
        vtkPolyDataToImageStencil,
    )

    scale = 0.67
    origin = v.min(0) - 4
    size = np.ceil((v.max(0) + 4 - origin) / scale).astype(int)
    points = vtkPoints()
    points.SetData(numpy_to_vtk(v.astype("f"), deep=1))
    cells = vtkCellArray()
    cells.SetData(
        numpy_to_vtkIdTypeArray(np.arange(len(f) + 1, dtype=np.int64) * 3, deep=1),
        numpy_to_vtkIdTypeArray(f.ravel().astype(np.int64), deep=1),
    )
    mesh = vtkPolyData()
    mesh.SetPoints(points)
    mesh.SetPolys(cells)
    st = vtkPolyDataToImageStencil()
    st.SetInputData(mesh)
    st.SetOutputOrigin(*origin)
    st.SetOutputSpacing(scale, scale, scale)
    st.SetOutputWholeExtent(
        0, int(size[0] - 1), 0, int(size[1] - 1), 0, int(size[2] - 1)
    )
    out = vtkImageStencilToImage()
    out.SetInputConnection(st.GetOutputPort())
    out.SetInsideValue(1)
    out.SetOutsideValue(0)
    out.SetOutputScalarTypeToUnsignedChar()
    out.Update()
    mask = (
        vtk_to_numpy(out.GetOutput().GetPointData().GetScalars())
        .reshape(*size[::-1])
        .transpose(2, 1, 0)
        > 0
    )
    sdf = (distance_transform_edt(~mask) - distance_transform_edt(mask)) * scale
    sdf = gaussian_filter(sdf, 0.72)
    grad = np.gradient(sdf.astype("f"), scale)

    def distance(pos):
        coords = (pos - origin).T / scale
        return [
            map_coordinates(t, coords, order=1, mode="nearest") for t in (sdf, *grad)
        ]

    return distance


def quiver(a, m, px):
    (p,) = [
        prim
        for prim in a.a.meshes[0].primitives
        if a.a.materials[prim.material].name == "Quiver and arrows"
    ]
    at = p.attributes
    w = a.get(at.WEIGHTS_0).astype(float)
    w /= w.sum(1, keepdims=True)
    j = a.get(at.JOINTS_0)
    v = a.get(at.POSITION)
    B = (m[a.ids] @ a.inv)[:, :3]
    return np.einsum("vijk,vi,vk->vj", B[j], w, np.c_[v, np.ones(len(v))]) * px, a.get(
        p.indices
    ).reshape(-1, 3)


def surface(q, f):
    """Sample the long quiver triangles so the bow cannot slip between rings."""
    tri = q[f]
    result = [q]
    for _ in range(10):
        lengths = np.sum((np.roll(tri, -1, axis=1) - tri) ** 2, axis=2)
        mask = lengths.max(1) > 0.55**2
        if not mask.any():
            break
        ind = lengths[mask].argmax(1)
        a, b, c = tri[mask][
            np.arange(len(ind))[:, None], (ind[:, None] + np.arange(3)) % 3
        ].transpose(1, 0, 2)
        mid = (a + b) * 0.5
        result.append(mid)
        tri = np.concatenate(
            [np.stack([a, mid, c], axis=1), np.stack([mid, b, c], axis=1)]
        )
    return np.vstack(result)


def trace(b, c, k, m, a, px, base, R):
    """Attract the wood to thin warm pixels away from the projected staff."""
    axes = cameras().reshape(-1, 3)
    shaft = m[a.names["Staff"]]
    ends = shaft[:3, 3] * px + np.array([-36.54, 36.54])[:, None] * shaft[:3, 1]
    segment = (ends @ axes.T).reshape(2, 16, 2)
    field = np.zeros((16, 192, 192), "f")
    for d, layer in enumerate(field):
        rgb, mask, x, y = _reference(b, c.extras["actionId"], d, k)
        yy, xx = np.nonzero(mask)
        P = np.column_stack([xx + x + 0.5, yy + y + 0.5])
        axis = segment[1, d] - segment[0, d]
        delta = P - segment[0, d]
        away = (
            np.linalg.norm(
                delta
                - np.clip(delta @ axis / max(0.001, axis @ axis), 0, 1)[:, None] * axis,
                axis=1,
            )
            > 1.65
        )
        r, g, blue = rgb[mask].astype(float).T
        gold = (r > g + 8) & (g > blue + 6) & (r > 63) & away
        thin = distance_transform_edt(~binary_opening(mask, iterations=2))[mask] > 1.65
        z = np.zeros_like(layer)
        z[yy + y + 96, xx + x + 96] = 1
        layer[:] = 1.65 * gaussian_filter(
            np.minimum(5, distance_transform_edt(z == 0)), 0.52
        )
        z[:] = 0
        z[yy + y + 96, xx + x + 96] = gold * (0.24 + thin * 2.85)
        layer -= gaussian_filter(z, 0.75) * 3 + gaussian_filter(z, 2.1) * 2
    t = np.linspace(-1, 1, 61)
    body = a.skin(m) * px
    distance = distancefield(body, a.faces)
    body = np.vstack([body, surface(*quiver(a, m, px))])
    # A bent cord passes over the chest. Fit its central contact in bow space.
    pts = np.column_stack([0 * t, HALF * t, -DEPTH * t * t])
    string = np.column_stack([0 * t, HALF * t, -DEPTH + 0 * t])
    shape = (1 - abs(t))[:, None]
    rad = np.r_[np.full(len(t), 0.99), np.full(len(t), 0.78)]
    tree = cKDTree(body)

    def obj(x, weight):
        rot = Rotation.from_rotvec(x[3:6]).as_matrix() @ R
        test = np.vstack([pts, string + shape * x[6:]])
        v = test @ rot.T
        pos = base + x[:3] + v
        value, grad = lookup(pos[None, : len(t)], field[None], axes)
        g = np.zeros_like(pos)
        g[: len(t)] = grad[0] / 976
        dist, idx = tree.query(pos)
        der = (pos - body[idx]) / dist[:, None].clip(0.0001)
        ds, *deriv = distance(pos)
        der = np.where((ds < dist)[:, None], np.column_stack(deriv), der)
        miss = np.minimum(0, np.minimum(dist, ds) - rad)
        g += weight * 2 * miss[:, None] * der
        penalty = np.array([0.007] * 3 + [0.14] * 3 + [0.011, 0.016, 0.004])
        # Apply the transpose of the SO(3) left Jacobian to the world torque.
        r = x[3:6]
        l = max(np.linalg.norm(r), 1e-5)
        g0 = np.cross(v, g).sum(0)
        g1 = np.cross(r, g0)
        torque = (
            g0 - (1 - np.cos(l)) / l**2 * g1 + (l - np.sin(l)) / l**3 * np.cross(r, g1)
        )
        return (
            value / 976 + penalty @ (x * x) + weight * (miss @ miss),
            np.r_[g.sum(0), torque, (g[len(t) :] * shape).sum(0) @ rot]
            + 2 * x * penalty,
        )

    return obj


def fit(b, c, a, tr, ref):
    w = world_matrices(a, tr)[:-1]
    n = len(w)
    px = prop_scale(a, b)
    for name in ("Bow", "Top string", "Bottom string", "ExtractionArrow"):
        _initialize(tr, name, n)
    i = a.names["Spine01"]
    pos = np.array([-1.0, 44.0, -7.5]) / px
    q = Rotation.from_euler("z", -38, degrees=True) * Rotation.from_euler(
        "y", 180, degrees=True
    )
    tr["Bow", "translation"][:n] = pos + (w[:, i, :3, 3] - ref[:3, 3])
    tr["Bow", "scale"][:n] = [0.74, HALF / 21.42, DEPTH / 8.19]
    objectives = [
        trace(b, c, k, w[k], a, px, tr["Bow", "translation"][k] * px, q.as_matrix())
        for k in range(n)
    ]
    units = np.array([1.0, 1.0, 1.0, 0.08, 0.08, 0.08, 1.0, 1.0, 1.0])

    def joint(z, weight):
        x = z.reshape(n, 9) * units
        results = [f(u, weight) for f, u in zip(objectives, x)]
        g = np.stack([r[1] for r in results]) * units
        delta = np.diff(z.reshape(n, 9), axis=0, append=z.reshape(n, 9)[:1])
        if not c.extras["loop"]:
            delta[-1] = 0
        return (
            float(sum(r[0] for r in results)) + 0.023 * (delta**2).sum(),
            (g + 0.046 * (np.roll(delta, 1, axis=0) - delta)).ravel(),
        )

    def solve(x):
        z = np.tile(np.array(x) / units, n)
        for weight in (0.0003, 0.012, 0.22, 1.7):
            res = minimize(
                joint,
                z,
                args=(weight,),
                jac=True,
                method="L-BFGS-B",
                options={"maxiter": 55},
            )
            z = res.x
        return res

    res = solve([0, 0, 0, 0.45, 0.08, 0.08, 0, 0, -6])
    if not np.isfinite(res.fun):
        raise ValueError(f"{c.name} bow fit failed")
    for k, x in enumerate(res.x.reshape(n, 9) * units):
        pos = tr["Bow", "translation"][k] * px + x[:3]
        rot = Rotation.from_rotvec(x[3:6]).as_matrix() @ q.as_matrix()
        tr["Bow", "translation"][k] = pos / px
        tr["Bow", "rotation"][k] = Rotation.from_matrix(rot).as_quat()
        for sign, node in STRINGS:
            tip = pos + rot @ np.array([0, HALF * sign, -DEPTH])
            delta = rot @ (x[6:] - [0, HALF * sign, 0])
            _put(
                tr,
                node,
                k,
                tip / px,
                _axes(delta, rot[:, 0]),
                [0.2162, np.linalg.norm(delta) / 63, 0.2162],
            )


def follow(tr, name, steps, px):
    """Keep both ends on the limbs and the two string segments joined."""
    if name not in ACTIONS or ("Bow", "translation") not in tr:
        return
    # In opposite steps the raised shoulder and thigh pass close to the sling.
    # Lift the bow off the shoulder, then take up slack over the raised thigh.
    shoulders, thighs = {
        "StrafingRightSword": (0, 3),
        "StrafingLeftSword": (4, 1),
    }.get(name, (-1, -1))
    for k, grip in enumerate(tr["Bow", "translation"]):
        frame, phase = divmod(k, steps)
        if not phase:
            continue
        m = Rotation.from_quat(tr["Bow", "rotation"][k]).as_matrix()
        joins = []
        for _, node in STRINGS:
            axis = Rotation.from_quat(tr[node, "rotation"][k]).as_matrix()[:, 1]
            joins.append(
                tr[node, "translation"][k] + axis * tr[node, "scale"][k, 1] * 63 / px
            )
        nock = np.mean(joins, axis=0)
        factor = np.sin(np.pi * phase / steps) / px
        if frame == shoulders:
            grip += 0.29 * m[:, 2] * factor
        if frame == thighs:
            nock[1] += 1.35 * factor
        for sign, node in STRINGS:
            tip = grip + m @ np.array([0, HALF * sign, -DEPTH]) / px
            delta = nock - tip
            tr[node, "translation"][k] = tip
            tr[node, "rotation"][k] = _axes(delta, m[:, 0])
            tr[node, "scale"][k, 1] = np.linalg.norm(delta) * px / 63


def refine(src, dst):
    if (
        src.name != "RobinHood.glb"
        or src.resolve() == dst.resolve()
        or (dst.exists() and dst.samefile(src))
    ):
        raise ValueError("Provide RobinHood.glb and a separate output")
    actor, _ = subset(src, ("WaitingUpright",))
    clip = next(c for c in actor.a.animations if c.name == "WaitingUpright")
    ref = world_matrices(actor, tracks_for(actor, clip))[0, actor.names["Spine01"]]

    def apply(b, c, a, tr, orig):
        if ("Bow", "translation") in orig:
            raise ValueError(f"{c.name} already has a bow")
        fit(b, c, a, tr, ref)

    refit(src, dst, only=ACTIONS, hook=apply)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("src", type=Path)
    p.add_argument("dst", type=Path)
    refine(**vars(p.parse_args()))
