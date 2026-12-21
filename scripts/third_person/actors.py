"""Bake skinned walk cycles for the third-person viewer."""

import struct
from io import BytesIO
from pathlib import Path

import numpy as np
import pygltflib
from PIL import Image
from scipy.spatial.transform import Rotation, Slerp

OUTPUT = Path(__file__).resolve().parents[2] / "output"


class File:
    """Read the packed skin, texture and animation buffers in the cast GLBs."""

    def __init__(self, path):
        self.a = pygltflib.GLTF2().load(path)
        self.data = self.a.binary_blob()
        self.nodes = self.a.nodes
        self.names = {node.name: i for i, node in enumerate(self.nodes)}

    def view(self, index):
        view = self.a.bufferViews[index]
        start = view.byteOffset or 0
        return memoryview(self.data)[start:start + view.byteLength]

    def get(self, index):
        accessor = self.a.accessors[index]
        cols = {"VEC3": 3, "VEC4": 4, "VEC2": 2, "MAT4": 16, "SCALAR": 1}[accessor.type]
        dtype = {5126: "<f4", 5123: "<u2", 5125: "<u4", 5121: "u1"}[accessor.componentType]
        if self.a.bufferViews[accessor.bufferView].byteStride not in (None, cols * np.dtype(dtype).itemsize):
            raise ValueError("Interleaved vertex data")
        return np.frombuffer(self.view(accessor.bufferView), dtype, count=accessor.count * cols,
                             offset=accessor.byteOffset or 0).reshape(-1, cols)

    def transforms(self, pose):
        matrices = np.zeros((len(self.nodes), 4, 4))

        def visit(index, parent):
            node = self.nodes[index]
            local = np.eye(4)
            if node.matrix:
                local = np.array(node.matrix).reshape(4, 4).T
            else:
                local[:3, 3] = pose.get((node.name, "translation"), node.translation or [0]*3)
                rotation = pose.get((node.name, "rotation"), node.rotation or [0, 0, 0, 1])
                local[:3, :3] = Rotation.from_quat(rotation).as_matrix() * (node.scale or [1]*3)
            matrices[index] = parent @ local
            for child in node.children:
                visit(child, matrices[index])

        for root in self.a.scenes[self.a.scene or 0].nodes:
            visit(root, np.eye(4))
        return matrices


SOURCES = {
    "robin": ("robin-colors/Robin-Sculpt.glb", "WalkingUpright"),
    "guard": ("intro-duel/commander-z-walking_glb.glb", "Armature|walking_man|baselayer"),
    "richard": ("richard/Hooded-Richard.glb", "Walk"),
}
FRAMES = 12


def walk(model, name):
    clip = next(a for a in model.a.animations if a.name == name)
    poses = [{} for _ in range(FRAMES)]
    # Tracks share a time grid and repeat the initial pose at the final
    # key. Two of these clips start at 1/30 s instead of zero.
    keys = model.get(clip.samplers[0].input).ravel()
    times = np.linspace(float(keys[0]), float(keys[-1]), FRAMES, endpoint=False)
    for channel in clip.channels:
        sampler = clip.samplers[channel.sampler]
        if sampler.interpolation != "LINEAR" or not np.array_equal(
            keys, model.get(sampler.input).ravel()
        ):
            raise ValueError(f"Unexpected sampling in {name}")
        node = model.nodes[channel.target.node]
        path = channel.target.path
        values = model.get(sampler.output)
        if path == "scale" and np.allclose(values, node.scale or [1, 1, 1]):
            continue
        if path == "rotation":
            samples = Slerp(keys, Rotation.from_quat(values))(times).as_quat()
        elif path == "translation":
            samples = np.column_stack([np.interp(times, keys, v) for v in values.T])
        else:
            raise ValueError(f"Unsupported track {node.name}.{path}")
        for pose, value in zip(poses, samples):
            pose[node.name, path] = value
    return np.stack([model.transforms(pose) for pose in poses])


def texture(model, index, uv):
    source = model.a.textures[index].source
    with Image.open(BytesIO(model.view(model.a.images[source].bufferView))) as im:
        pixels = np.asarray(im.convert("RGB"))
    # glTF uses top-left UVs. Sample with repeat wrapping and bilinear
    # filtering in linear RGB, decoding only the contributing texels.
    h, w = pixels.shape[:2]
    xy = uv * [w, h] - 0.5
    base = np.floor(xy).astype(int)
    result = np.zeros((len(uv), 3))
    for dx in (0, 1):
        for dy in (0, 1):
            x, y = (base + [dx, dy]).T
            weight = (1 - np.abs(xy - base - [dx, dy])).prod(axis=1)
            c = pixels[y % h, x % w] / 255.0
            linear = np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)
            result += weight[:, None] * linear
    return result


def colors(model, primitive, count):
    attrs = primitive.attributes
    pbr = model.a.materials[primitive.material].pbrMetallicRoughness
    rgb = np.ones((count, 3)) * pbr.baseColorFactor[:3]
    if pbr.baseColorTexture is not None:
        rgb *= texture(model, pbr.baseColorTexture.index, model.get(attrs.TEXCOORD_0))
    if attrs.COLOR_0 is not None:
        rgb *= model.get(attrs.COLOR_0)[:, :3]
    rgb = np.clip(rgb, 0, 1)
    return np.where(rgb <= 0.0031308, 12.92 * rgb, 1.055 * rgb ** (1 / 2.4) - 0.055)


def bake(model, transforms, texture_path):
    skin = model.a.skins[0]
    inverse = model.get(skin.inverseBindMatrices).reshape(-1, 4, 4).transpose(0, 2, 1)
    bones = (transforms[:, skin.joints] @ inverse).astype("f4")
    parts, triangles = [], []
    offset = 0
    for primitive in model.a.meshes[0].primitives:
        attrs = primitive.attributes
        position = model.get(attrs.POSITION)
        normal = model.get(attrs.NORMAL)
        joints = model.get(attrs.JOINTS_0)
        weights = model.get(attrs.WEIGHTS_0).astype("f4")
        weights /= weights.sum(axis=1, keepdims=True)
        part = np.empty((FRAMES, len(position), 9), dtype="<f4")
        if not parts:
            pbr = model.a.materials[primitive.material].pbrMetallicRoughness
            source = model.a.textures[pbr.baseColorTexture.index].source
            with Image.open(BytesIO(model.view(model.a.images[source].bufferView))) as im:
                im.thumbnail((2048, 2048), Image.Resampling.LANCZOS)
                im.convert("RGB").convert("RGBA").save(texture_path)
            part[:, :, 6:8] = model.get(attrs.TEXCOORD_0)
            part[:, :, 8] = -1
        else:
            part[:, :, 6:] = colors(model, primitive, len(position))
        for frame, matrices in zip(part, bones):
            blend = np.einsum("vi,vijk->vjk", weights, matrices[joints, :3])
            linear = blend[:, :, :3]
            frame[:, :3] = np.einsum("vij,vj->vi", linear, position) + blend[:, :, 3]
            n = np.einsum("vij,vj->vi", linear, normal)
            frame[:, 3:6] = n / np.linalg.norm(n, axis=1, keepdims=True)
        parts.append(part)
        triangles.append(model.get(primitive.indices).ravel().astype("<u4") + offset)
        offset += len(position)

    vertices = np.concatenate(parts, axis=1)
    # The first primitive is the body. Ignore carried equipment when
    # measuring stature and finding the soles, and keep one scale per walk.
    body_y = parts[0][:, :, 1]
    vertices[:, :, 1] -= body_y.min(axis=1)[:, None]
    # The clips loop in place. A fixed center preserves lateral sway.
    feet = [model.names[s + "Foot"] for s in ("Left", "Right")]
    center = transforms[:, feet, :3, 3].mean(axis=(0, 1))
    vertices[:, :, [0, 2]] -= center[[0, 2]]
    vertices[:, :, :3] *= 1.8 / np.ptp(body_y, axis=1).mean()
    return vertices, np.concatenate(triangles).astype("<u4")


def main():
    directory = OUTPUT / "third-person"
    directory.mkdir(exist_ok=True)
    for actor, (source, clip) in SOURCES.items():
        model = File(str(OUTPUT / source))
        frames, indices = bake(model, walk(model, clip), directory / f"{actor}.png")
        if not np.isfinite(frames).all() or indices.max() >= frames.shape[1] or indices.size % 3:
            raise ValueError(f"Invalid mesh for {actor}")
        path = directory / f"{actor}.bin"
        with path.open("wb") as stream:
            stream.write(struct.pack("<I", len(frames)))
            for frame in frames:
                stream.write(struct.pack("<II", len(frame), len(indices)))
                stream.write(frame.tobytes())
                stream.write(indices.tobytes())
        print(f"{path.name}: {len(frames)} frames, {frames.shape[1]} vertices, {len(indices)//3} triangles")


if __name__ == "__main__":
    main()
