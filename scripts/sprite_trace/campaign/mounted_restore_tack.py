"""An articulated bridle, leather reins, flail and linked chain for mounted actors."""

import numpy as np
import trimesh as tr
from scipy.interpolate import BSpline
from scipy.spatial.transform import Rotation

from mounted_restore_cloth import panels
from mounted_restore_mount import skin

SHAFT = 0.355
CHAIN = 0.224


def accessor(doc, binary, array, indices=False):
    arr = np.ascontiguousarray(array)
    if not len(arr) or not np.isfinite(arr).all():
        raise ValueError("Invalid mounted geometry")
    target = 34963 if indices else 34962
    acc = {
        "bufferView": len(doc["bufferViews"]),
        "componentType": {"f": 5126, "H": 5123, "I": 5125}[arr.dtype.char],
        "count": len(arr),
        "type": "SCALAR" if arr.ndim == 1 else f"VEC{arr.shape[1]}",
        "min": np.atleast_1d(arr.min(0)).tolist(),
        "max": np.atleast_1d(arr.max(0)).tolist(),
    }
    doc["accessors"].append(acc)
    doc["bufferViews"].append(
        {
            "buffer": 0,
            "target": target,
            "byteOffset": len(binary),
            "byteLength": arr.nbytes,
        }
    )
    binary.extend(arr.tobytes())
    binary.extend(bytes(-len(binary) % 4))
    return len(doc["accessors"]) - 1


def sweep(v, normals, closed=False):
    """Connect successive cross sections with a consistent winding."""
    rows, m = v.shape[:2]
    base = np.arange(rows * m).reshape(rows, m)
    b = np.roll(base, -1, axis=0)
    if not closed:
        base, b = base[:-1], b[:-1]
    c = np.roll(base, -1, axis=1)
    d = np.roll(b, -1, axis=1)
    faces = np.stack([base, c, b, c, d, b], axis=-1).reshape(-1, 3)
    v = v.reshape(-1, 3)
    normals = normals.reshape(-1, 3)
    # A bent stirrup and a closed link can use opposite section frames.
    # Rein rings coincide until skinned and use the forward winding by default.
    i, j, k = v[faces[0]]
    if np.cross(j - i, k - i) @ normals[0] < 0:
        faces = faces[:, ::-1]
    return v, normals, faces


def oval_link(turn):
    """A closed elliptical wire loop, with each alternate link turned sideways."""
    t = (np.arange(20) * np.pi / 10)[:, None]
    radial = np.column_stack([np.cos(t), np.zeros_like(t), np.sin(t)])
    path = radial * [0.0085, 0.0, 0.016]
    radial *= np.array([0.016, 0.0, 0.0085])
    radial /= np.linalg.norm(radial, axis=1, keepdims=True)
    s = np.arange(8) * np.pi / 4
    normal = (
        radial[:, None, :] * np.cos(s)[:, None]
        + np.array([0, 1, 0]) * np.sin(s)[:, None]
    )
    v = path[:, None, :] + 0.00225 * normal
    R = Rotation.from_euler("z", turn).as_matrix()
    return sweep(v @ R.T, normal @ R.T, True)


class Tack:
    def __init__(self, joints):
        self.joints = joints
        self.blocks = []
        self.length = 0

    def append(self, joint, array, rgb, skin=None):
        v, n, faces = array
        if skin is None:
            weights = np.zeros((len(v), 4))
            joints = np.zeros_like(weights)
            joints[:, 0] = self.joints[joint]
            weights[:, 0] = 1.0
        else:
            joints, weights = skin
        factors = np.broadcast_to(rgb, v.shape).astype(float)
        linear = np.clip(factors / 255.0, 0.0, 1.0) ** 2.2
        self.blocks.append((v, n, linear, joints, weights, faces + self.length))
        self.length += len(v)

    def mesh(self, joint, m, rgb):
        self.append(
            joint, (np.asarray(m.vertices), np.asarray(m.vertex_normals), m.faces), rgb
        )

    def surface(self, joint, profile, color, n=20):
        m = tr.creation.revolve(np.array(profile), sections=n)
        # Subtle variation around the shaft preserves a legible grain at rest.
        x, y, z = m.vertices.T
        angle = np.arctan2(y, x)
        grain = (
            1.0 + 0.055 * np.sin(7 * angle + z * 13) + 0.038 * np.cos(5 * angle - 3 * z)
        )
        self.mesh(joint, m, grain[:, None] * color)

    def weapon(self):
        bronze = np.array([181, 120, 54])
        high = np.array([224, 167, 89])
        dark = np.array([87, 53, 30])
        steel = np.array([151, 149, 136])
        self.surface(
            "Handle",
            [
                [0, -0.064],
                [0.0105, -0.061],
                [0.0115, -0.041],
                [0.0107, 0.090],
                [0.012, 0.145],
                [0.011, 0.287],
                [0.0115, SHAFT - 0.013],
                [0, SHAFT - 0.012],
            ],
            [139, 76, 34],
        )
        for i in range(12):
            z = -0.037 + 0.010 * i
            self.surface(
                "Handle",
                [
                    [0, z],
                    [0.0111, z],
                    [0.0124, z + 0.002],
                    [0.0122, z + 0.008],
                    [0.011, z + 0.010],
                    [0, z + 0.010],
                ],
                dark + (i % 3) * 3,
                14,
            )
        for z in (-0.043, 0.085, SHAFT - 0.044):
            self.surface(
                "Handle",
                [
                    [0, z - 0.0038],
                    [0.0125, z - 0.0038],
                    [0.0144, z - 0.0028],
                    [0.0144, z + 0.0028],
                    [0.0125, z + 0.0038],
                    [0, z + 0.0038],
                ],
                high,
            )
        self.surface(
            "Handle",
            [
                [0, -0.080],
                [0.008, -0.078],
                [0.017, -0.072],
                [0.020, -0.062],
                [0.018, -0.054],
                [0.012, -0.047],
                [0, -0.047],
            ],
            bronze,
        )
        self.surface(
            "Handle",
            [
                [0, SHAFT - 0.035],
                [0.013, SHAFT - 0.035],
                [0.0155, SHAFT - 0.028],
                [0.016, SHAFT - 0.013],
                [0.012, SHAFT - 0.007],
                [0.010, SHAFT],
                [0, SHAFT],
            ],
            bronze,
        )
        for z in (SHAFT - 0.031, SHAFT - 0.014, -0.063):
            r = 0.017 if z > 0 else 0.021
            self.surface(
                "Handle",
                [[0, z - 0.002], [r, z - 0.002], [r, z + 0.002], [0, z + 0.002]],
                high,
            )
        self.mesh(
            "Handle",
            tr.creation.icosphere(2, 0.012).apply_translation([0, 0, SHAFT]),
            steel * 0.72,
        )
        for i in range(8):
            v, n, f = oval_link(i * np.pi / 2)
            self.append(
                "Chain",
                (v + [0, 0, 0.009 + i * 0.0232], n, f),
                (1.0 + 0.14 * n[:, 2:]) * steel * 0.82,
            )
        self.surface(
            "Chain",
            [[0, 0.180], [0.012, 0.180], [0.016, 0.185], [0.017, 0.189], [0, 0.189]],
            bronze,
        )
        z = np.array([0.0, 0.0, CHAIN])
        head = tr.creation.icosphere(3, 0.044)
        x, y, h = head.vertices.T
        mottling = (
            1.0
            + 0.07 * np.sin(167 * x - 31 * y) * np.cos(240 * h)
            + 0.035 * np.cos(450 * x + 271 * y)
        )
        self.mesh("Chain", head.apply_translation(z), mottling[:, None] * steel)
        for d in (-1, 1):
            band = tr.creation.torus(
                0.0426, 0.0019, major_sections=30, minor_sections=8
            )
            self.mesh(
                "Chain", band.apply_translation(z + [0, 0, d * 0.0115]), steel * 0.75
            )
        # The swivel occupies the negative pole.
        for axis in np.vstack((np.eye(3), -np.eye(3)[:2])):
            tip = tr.creation.revolve(
                np.array(
                    [
                        [0, 0.038],
                        [0.013, 0.041],
                        [0.013, 0.044],
                        [0.010, 0.047],
                        [0.002, 0.068],
                        [0, 0.073],
                    ]
                ),
                sections=10,
            )
            tip.apply_transform(tr.geometry.align_vectors([0, 0, 1], axis))
            trim = tip.vertices @ axis
            self.mesh(
                "Chain",
                tip.apply_translation(z),
                steel[None, :]
                * (0.69 + np.clip((trim - 0.042) * 19, 0, 0.55))[:, None],
            )

    def stirrup(self, side):
        """An iron tread and a rounded bracket, suspended from a saddle leather."""
        warm = np.array([180.0, 126.0, 72.0])
        metal = np.array([104.0, 96.0, 87.0])

        def segment(a, b, r, color):
            x, y = np.array(a, dtype=float), np.array(b, dtype=float)
            part = tr.creation.cylinder(r, segment=np.stack((x, y)), sections=12)
            self.mesh("Barrel", part, color)

        pos = np.array([side * 0.261, 0.600, 0.107])
        step = tr.creation.box([0.108, 0.008, 0.035]).apply_translation(pos)
        self.mesh("Barrel", step, metal * 0.78)
        for z in (-0.013, 0.013):
            segment(pos + [-0.054, 0, z], pos + [0.054, 0, z], 0.005, metal)
        for dx in (-0.04, -0.02, 0, 0.02, 0.04):
            segment(
                pos + [dx, 0.003, -0.014], pos + [dx, 0.003, 0.014], 0.0025, warm * 0.65
            )
        arc = np.linspace(0, np.pi, 19)
        border = np.column_stack(
            [0.054 * np.cos(arc), 0.057 + 0.066 * np.sin(arc), np.zeros_like(arc)]
        )
        points = np.vstack([[0.054, 0, 0], border, [-0.054, 0, 0]]) + pos
        tangent = np.gradient(points, axis=0)
        tangent /= np.linalg.norm(tangent, axis=1, keepdims=True)
        lateral = np.cross(tangent, [0.0, 0.0, 1.0])
        phase = np.arange(12) * np.pi / 6.0
        normal = (
            lateral[:, None] * np.cos(phase)[:, None]
            + np.array([0.0, 0.0, 1.0]) * np.sin(phase)[:, None]
        )
        self.append("Barrel", sweep(points[:, None] + 0.0059 * normal, normal), metal)
        for point in (points[0], points[-1], points[len(points) // 2]):
            self.mesh(
                "Barrel", tr.creation.icosphere(1, 0.008).apply_translation(point), warm
            )
        near = np.array([side * 0.162, 0.806, 0.102])
        far = pos + [0.0, 0.122, 0.0]
        strap = tr.creation.box([0.012, 0.025, np.linalg.norm(near - far)])
        local = tr.geometry.align_vectors([0.0, 0.0, 1.0], far - near)
        strap.apply_transform(local)
        self.mesh("Barrel", strap.apply_translation((near + far) / 2.0), [94, 54, 30])

    def strap(self, side):
        """One rounded leather ribbon per side, with six clamped control rings."""
        first = self.joints[f"Rein{side}_0"]
        t = np.linspace(0, 1.0, 35)
        knots = np.r_[np.zeros(4), 1 / 3, 2 / 3, np.ones(4)]
        weights = BSpline(knots, np.eye(6), 3)(t)
        ids = np.argsort(-weights, axis=1)[:, :4]
        w = np.take_along_axis(weights, ids, axis=1)
        if not np.allclose(w.sum(1), 1.0):
            raise ValueError("Malformed bridle control weights")
        s = np.arange(10) * np.pi / 5
        profile = np.column_stack(
            [0.00245 * np.cos(s), 0.0072 * np.sin(s), np.zeros_like(s)]
        )
        normals = np.column_stack([np.cos(s), 0.34 * np.sin(s), np.zeros_like(s)])
        normals /= np.linalg.norm(normals, axis=1, keepdims=True)
        ring = np.broadcast_to(profile, (len(t), *profile.shape))
        array = sweep(ring, np.broadcast_to(normals, ring.shape))
        rgb = np.array([86, 46, 25]) + (abs(np.sin(s))[:, None] ** 5) * [45, 33, 23]
        skin = (np.repeat(ids + first, len(s), axis=0), np.repeat(w, len(s), axis=0))
        self.append(None, array, np.tile(rgb, (len(t), 1)), skin)
        start = f"Rein{side}_0"
        self.mesh(start, tr.creation.icosphere(2, 0.0085), [203, 151, 78])
        for dz in (0.008, 0.025):
            ferrule = tr.creation.cylinder(0.0086, 0.0032, sections=12)
            ferrule.apply_scale([0.42, 1, 1])
            self.mesh(start, ferrule.apply_translation([0, 0, dz]), [210, 156, 76])

    def finish(self, doc, binary, fabric=False):
        v, n, rgb, j, w, f = [np.vstack(p) for p in zip(*self.blocks, strict=True)]
        j[w == 0] = 0
        attrs = {}
        for name, value in [
            ("POSITION", v),
            ("NORMAL", n),
            ("COLOR_0", rgb),
            ("JOINTS_0", j),
            ("WEIGHTS_0", w),
        ]:
            attrs[name] = accessor(
                doc, binary, value.astype("<u2" if name == "JOINTS_0" else "<f4")
            )
        mat = {
            "name": "Leather, brass and iron",
            "doubleSided": True,
            "pbrMetallicRoughness": {"metallicFactor": 0.26, "roughnessFactor": 0.54},
        }
        if fabric:
            mat = {
                "name": "Livery",
                "doubleSided": True,
                "pbrMetallicRoughness": {
                    "metallicFactor": 0.0,
                    "roughnessFactor": 0.86,
                },
            }
        doc["materials"].append(mat)
        return {
            "attributes": attrs,
            "indices": accessor(doc, binary, f.astype("<u4").ravel(), True),
            "material": len(doc["materials"]) - 1,
        }


def replace(actor, doc, binary):
    """Keep the original textured body and replace only existing mounted equipment."""
    ids = {actor.nodes[node].name: i for i, node in enumerate(actor.ids)}
    mask = actor.j[:, 0] >= ids["Rein-1_0"]
    split = np.flatnonzero(mask)[0]
    faces = actor.faces
    gear = mask[faces]
    if not mask[split:].all() or np.any(gear.any(1) != gear.all(1)):
        raise ValueError("The mounted gear is not separate from the body")
    (body,) = doc["meshes"][0]["primitives"]
    body["indices"] = accessor(doc, binary, faces[~gear.any(1)].ravel(), True)
    j, w = skin(actor)
    changed = {"JOINTS_0": j, "WEIGHTS_0": w}
    for name, i in body["attributes"].items():
        data = changed[name] if name in changed else actor.get(i)
        body["attributes"][name] = accessor(doc, binary, data[:split])
    tack = Tack(ids)
    tack.weapon()
    for side in (-1, 1):
        tack.strap(side)
        tack.stirrup(side)
    extras = doc["meshes"][0]["primitives"]
    extras.append(tack.finish(doc, binary))
    v, n, color, j, w, f = panels(actor)
    cloth = Tack(ids)
    cloth.append(None, (v, n, f), color, (j, w))
    extras.append(cloth.finish(doc, binary, fabric=True))
