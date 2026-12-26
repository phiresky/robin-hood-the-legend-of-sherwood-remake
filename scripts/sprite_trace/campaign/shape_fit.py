"""Fit horizontal body dimensions from registered multi-view sprite masks.

Run with input GLBs and --out DIRECTORY. Only the skinned body's position,
normal and tangent buffers are edited. Unsuccessful fits pass through unchanged.
"""

import argparse
import base64
import io
import shutil
from pathlib import Path

import numpy as np
from scipy.ndimage import gaussian_filter, gaussian_filter1d, map_coordinates
from scipy.optimize import lsq_linear

from carryfit import save, subset
from fastbake import Fast, height
from fidelity import embedded_frames, load

ACTIONS = ("WaitingUpright", "WalkingUpright", "RunningUpright")
PARTS = ("head", "torso", "arms", "hips", "legs")
ASSETS = Path(__file__).resolve().parents[3] / "output/cast/CastViewer/assets"


def offsets(m):
    """Build unit horizontal offsets measured from the local bone axes."""
    rest = m.transforms()
    if not np.allclose(rest[m.ids] @ m.inv, np.eye(4), atol=1e-4):
        raise ValueError("Expected bind-space vertices")
    basis = np.zeros((len(PARTS), len(m.v), 3))
    for j, node in enumerate(m.ids):
        name = m.nodes[node].name
        side = next((s for s in ("Left", "Right") if name.startswith(s)), "")
        bone = name[len(side) :]
        if bone.startswith("Spine") or bone == "Shoulder":
            group = "torso"
        elif bone in ("Head", "neck", "headfront", "head_end"):
            group = "head"
        elif bone in ("Arm", "ForeArm"):
            group = "arms"
        elif bone in ("UpLeg", "Hips"):
            group = "hips"
        elif bone in ("Leg", "Foot", "ToeBase"):
            group = "legs"
        else:
            # Keep the grip points and hand attachments in place.
            continue
        idx, col = np.where(m.j == j)
        target = {
            "Arm": "ForeArm",
            "ForeArm": "Hand",
            "UpLeg": "Leg",
            "Leg": "Foot",
        }.get(bone)
        origin = rest[node, :3, 3]
        if bone == "Shoulder":
            origin = rest[m.names["Spine"], :3, 3]
        if group == "head":
            origin = rest[m.names["Head"], :3, 3]
        v = m.v[idx] - origin
        if target:
            axis = rest[m.names[side + target], :3, 3] - origin
            t = np.clip(v @ axis / (axis @ axis), 0, 1)
            v -= t[:, None] * axis
        if bone in ("Foot", "ToeBase"):
            v[:, 2] *= 0.25
        v[:, 1] = 0
        np.add.at(basis[PARTS.index(group)], idx, v * m.w[idx, col, None])
    return basis


class Field:
    """Smooth offsets across joint boundaries, coincident UV seams and clothing."""

    def __init__(self, m):
        self.v = m.v.astype(float)
        self.step = np.ptp(self.v[:, 1]) / 64
        self.grid = (self.v - self.v.min(0)).T / self.step + 5
        shape = tuple(np.ceil(self.grid.max(1)).astype(int) + 6)
        indices = np.ravel_multi_index(self.grid.round().astype(int), shape)

        def splat(values):
            grid = np.bincount(indices, weights=values, minlength=np.prod(shape))
            return gaussian_filter(grid.reshape(shape), 1.55)

        density = splat(np.ones(len(m.v))).clip(min=1e-9)
        self.fields = np.array(
            [[splat(v[:, i]) / density for i in [0, 2]] for v in offsets(m)]
        )
        self.basis = np.array([self.sample(field) for field in self.fields])

    def sample(self, field, shift=0):
        result = np.zeros_like(self.v)
        for i, channel in zip((0, 2), field, strict=True):
            result[:, i] = map_coordinates(
                channel, self.grid + shift, order=3, prefilter=False
            )
        return result

    def deform(self, coeff):
        return self.v + np.einsum("i,ijk->jk", coeff, self.basis)

    def gradient(self, coeff):
        field = np.einsum("i,ijklm->jklm", coeff, self.fields)
        eps = 0.01
        return np.eye(3) + np.stack(
            [
                (self.sample(field, d[:, None]) - self.sample(field, -d[:, None]))
                / (2 * eps * self.step)
                for d in eps * np.eye(3)
            ],
            axis=2,
        )


def canvas(mask, x, y):
    # Include the same window around the registered foot point at every step.
    a = np.zeros((100, 100), bool)
    x, y = round(x) + 50, round(y) + 75
    h, w = mask.shape
    a[max(y, 0) : y + h, max(x, 0) : x + w] = mask[
        max(-y, 0) : 100 - y, max(-x, 0) : 100 - x
    ]
    return a


def samples(fast, bank, assets):
    training, check = [], []
    for name in ACTIONS:
        clip = fast.clips.get(name)
        if not clip:
            continue
        rows = embedded_frames(assets, bank, clip.extras["actionId"])
        n = len(rows[0])
        matrices = list(fast.matrices(name, n))
        for j, k in enumerate(
            np.linspace(
                0, n - 1, min(n, 4 if name.startswith("Waiting") else 8), dtype=int
            )
        ):
            ref = []
            for row in rows:
                x, y, png = row[k]
                mask = load(io.BytesIO(base64.b64decode(png)))[1]
                ref.append(canvas(mask, x, y))
            dest = check if j % 2 or name == "RunningUpright" else training
            dest.append((matrices[k], ref))
    return training, check


def render(fast, samples, v):
    fast.v[: len(v), :3] = v
    masks = []
    for matrix, _ in samples:
        for raw, w, h, x, y in fast.render(matrix):
            rgb = np.frombuffer(raw, "u1").reshape(h, w, 3)
            mask = (rgb != [0, 251, 0]).any(2) & (rgb != [0, 0, 255]).any(2)
            masks.append(canvas(mask, x, y))
    return np.array(masks)


def profile(masks):
    return gaussian_filter1d(masks.sum(2, dtype=float), 1.5, axis=1).ravel()


def fit(fast, field, training):
    target = profile(np.vstack([r for _, r in training]))
    baseline = profile(render(fast, training, field.v))
    delta = np.array(
        [
            (profile(render(fast, training, field.v + 0.18 * dv)) - baseline) / 0.18
            for dv in field.basis
        ]
    ).T
    # Regularise weakly constrained limbs and cap changes to facial proportions.
    limit = np.array([0.14, 0.20, 0.25, 0.23, 0.25])
    penalty = 0.25 * np.sqrt(len(training) * 16) * np.diag(1 / limit)
    return lsq_linear(
        np.vstack([delta, penalty]),
        np.r_[target - baseline, np.zeros(len(PARTS))],
        bounds=(-limit, limit),
    ).x


def score(a, b):
    return np.mean((a & b).sum((1, 2)) / (a | b).sum((1, 2)))


def store(output, m, doc, v, gradient):
    data = bytearray(m.data)
    attrs = m.a.meshes[0].primitives[0].attributes

    def write(index, array):
        acc = doc["accessors"][index]
        view = doc["bufferViews"][acc["bufferView"]]
        start = view.get("byteOffset", 0) + acc.get("byteOffset", 0)
        original = m.get(index)
        if original.dtype == np.int8 and acc.get("normalized"):
            values = np.rint(127 * np.clip(array, -1, 1)).astype(np.int8)
        elif original.dtype == np.float32:
            values = np.asarray(array, dtype="<f4")
        else:
            raise ValueError("Unsupported vertex attribute encoding")
        if (
            values.shape != original.shape
            or values.nbytes + acc.get("byteOffset", 0) > view["byteLength"]
            or not np.isfinite(array).all()
            or not np.isfinite(values).all()
            or view.get("byteStride", values.strides[0]) != values.strides[0]
        ):
            raise ValueError("Invalid vertex attribute")
        data[start : start + values.nbytes] = values.tobytes()
        if "min" in acc or "max" in acc:
            acc.update(min=values.min(0).tolist(), max=values.max(0).tolist())

    def unit(v):
        return v / np.linalg.norm(v, axis=1, keepdims=True).clip(min=1e-10)

    write(attrs.POSITION, v)
    normals = m.get(attrs.NORMAL)
    write(
        attrs.NORMAL,
        unit(np.linalg.solve(gradient.transpose(0, 2, 1), normals[..., None])[..., 0]),
    )
    if attrs.TANGENT is not None:
        raw = m.get(attrs.TANGENT)
        tangents = raw.astype(float)
        if raw.dtype == np.int8:
            tangents /= 127
        tangents[:, :3] = unit(np.einsum("nij,nj->ni", gradient, tangents[:, :3]))
        write(attrs.TANGENT, tangents)
    save(output, m, doc, data)


def build(path, output, assets=ASSETS):
    path, output = Path(path), Path(output)
    if path.resolve() == output.resolve() or (
        output.exists() and path.samefile(output)
    ):
        raise ValueError("Use a separate output file")
    output.parent.mkdir(exist_ok=True, parents=True)
    bank = path.stem
    m, doc = subset(path, ACTIONS)
    fast = Fast(bank, height(bank), 1, model=m)
    if not np.array_equal(fast.v[: len(m.v), :3], m.v):
        raise ValueError("Expected skinned body first")
    training, check = samples(fast, bank, assets)
    if not training or not check:
        raise ValueError("Missing reference poses")
    field = Field(m)
    coeff = fit(fast, field, training)
    ref = np.vstack([r for _, r in check])
    before = score(ref, render(fast, check, m.v))
    for scale in [1, 0.75, 0.50]:
        gradient = field.gradient(coeff * scale)
        if np.linalg.det(gradient).min() < 0.38:
            continue
        v = field.deform(coeff * scale)
        after = score(ref, render(fast, check, v))
        if after > before + 0.003:
            store(output, m, doc, v, gradient)
            return before, after, coeff * scale
    shutil.copyfile(path, output)
    return before, before, np.zeros(len(PARTS))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("models", type=Path, nargs="+")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--assets", type=Path, default=ASSETS)
    args = parser.parse_args()
    for path in args.models:
        before, after, coeff = build(path, args.out / path.name, args.assets)
        print(
            path.stem,
            round(before, 4),
            round(after, 4),
            dict(zip(PARTS, coeff.round(3).tolist(), strict=True)),
            flush=True,
        )
