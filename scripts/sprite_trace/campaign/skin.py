"""Read dense, embedded campaign GLB buffers and evaluate linear blend skinning."""

from io import BytesIO

import numpy as np
import pygltflib as g
from PIL import Image
from scipy.sparse import csr_matrix
from scipy.spatial.transform import Rotation as Rot


def skin_rows(actor, vertices):
    """Precompute the weighted positions for repeated projections of a fixed mesh."""
    slots = actor.j[vertices].astype(int) * 4
    columns = (slots[..., None] + np.arange(4)).ravel()
    data = (actor.w[vertices, :, None] * actor.coords[vertices, None, :]).ravel()
    rows = np.arange(len(vertices) + 1) * slots.shape[1] * 4
    weights = csr_matrix(
        (data, columns, rows), shape=(len(vertices), len(actor.ids) * 4)
    )
    weights.eliminate_zeros()
    return weights


def skin_batch(rows, matrices):
    """Evaluate precomputed rows at several poses with inverse binds applied."""
    columns = matrices[:, :, :3, :].transpose(1, 3, 0, 2).reshape(rows.shape[1], -1)
    return (rows @ columns).reshape(rows.shape[0], len(matrices), 3).transpose(1, 0, 2)


def skin_frames(actor, world, scale, rows=None):
    """Stream full body positions for contact tests in bounded batches."""
    if rows is None:
        rows = skin_rows(actor, np.arange(len(actor.v)))
    for start in range(0, len(world), 8):
        palette = world[start : start + 8, actor.ids] @ actor.inv
        yield from np.ascontiguousarray(skin_batch(rows, palette) * scale)


class File:
    def __init__(self, path):
        self.a = path if isinstance(path, g.GLTF2) else g.GLTF2().load(path)
        self.data = self.a.binary_blob()
        self.nodes = self.a.nodes
        self.names = {n.name: i for i, n in enumerate(self.nodes)}

    def view(self, k):
        v = self.a.bufferViews[k]
        offset = v.byteOffset or 0
        return self.data[offset : offset + v.byteLength]

    def get(self, k):
        a = self.a.accessors[k]
        if a.sparse or self.a.bufferViews[a.bufferView].byteStride:
            raise ValueError(f"Expected a contiguous dense GLB accessor at index {k}")
        n = {"VEC3": 3, "VEC4": 4, "VEC2": 2, "MAT4": 16, "SCALAR": 1}[a.type]
        ar = np.frombuffer(
            self.view(a.bufferView),
            dtype={
                5120: "i1",
                5122: "i2",
                5126: "f4",
                5123: "u2",
                5125: "u4",
                5121: "u1",
            }[a.componentType],
            count=a.count * n,
            offset=a.byteOffset or 0,
        )
        return ar.reshape(a.count, n)

    def transforms(self, overrides=None):
        """Compose local TRS, including animated visibility, down the hierarchy."""
        if overrides is None:
            overrides = {}
        M = np.zeros((len(self.nodes), 4, 4))

        def visit(i, parent):
            n = self.nodes[i]
            A = np.eye(4)
            if n.matrix:
                A = np.array(n.matrix).reshape(4, 4).T
            else:
                A[:3, 3] = overrides.get(
                    (n.name, "translation"), n.translation or [0] * 3
                )
                A[:3, :3] = Rot.from_quat(
                    overrides.get((n.name, "rotation"), n.rotation or [0, 0, 0, 1])
                ).as_matrix() * overrides.get((n.name, "scale"), n.scale or [1] * 3)
            M[i] = parent @ A
            for child in n.children:
                visit(child, M[i])

        for i in self.a.scenes[0].nodes:
            visit(i, np.eye(4))
        return M


class Actor(File):
    def __init__(self, path):
        super().__init__(path)
        a = self.a
        p = a.meshes[0].primitives[0]
        skin = a.skins[0]
        self.inv = (
            self.get(skin.inverseBindMatrices).reshape(-1, 4, 4).transpose(0, 2, 1)
        )
        self.ids = skin.joints
        self.v = self.get(p.attributes.POSITION)
        self.coords = np.column_stack([self.v, np.ones(len(self.v), "f")])
        self.w = self.get(p.attributes.WEIGHTS_0).astype("f")
        self.w /= self.w.sum(1, keepdims=True)
        self.j = self.get(p.attributes.JOINTS_0)
        self.uv = self.get(p.attributes.TEXCOORD_0)
        self.faces = self.get(p.indices).reshape(-1, 3)
        m = a.materials[p.material]
        tex = a.textures[m.pbrMetallicRoughness.baseColorTexture.index]
        self._pic_source = tex.source
        self.pic = self._texture(self._pic_source)

    def _texture(self, source):
        image = self.a.images[source]
        with Image.open(BytesIO(self.view(image.bufferView))) as im:
            return im.convert("RGB")

    def skin(self, M):
        B = (M[self.ids] @ self.inv).astype("f")[:, :3]
        return np.einsum("vijk,vi,vk->vj", B[self.j], self.w, self.coords)

    def render_atlas(self):
        """Pack independent base colors for the single-sampler sprite renderers."""
        images = {}
        for mesh in self.a.meshes:
            for pr in mesh.primitives:
                if pr.attributes.TEXCOORD_0 is None:
                    continue
                props = self.a.materials[pr.material].pbrMetallicRoughness
                source = self.a.textures[props.baseColorTexture.index].source
                images[pr.material] = source
        sources = list(dict.fromkeys(images.values()))
        if len(sources) == 1:
            # A uniform variant can change after the actor was opened. Only
            # reuse the default body image if its texture is still selected.
            source = sources[0]
            image = self.pic if source == self._pic_source else self._texture(source)
            return image, lambda pr: self.get(pr.attributes.TEXCOORD_0)
        w, h = self.pic.size
        atlas = Image.new("RGB", (w * len(sources), h))
        for i, source in enumerate(sources):
            with Image.open(BytesIO(self.view(self.a.images[source].bufferView))) as im:
                atlas.paste(im.convert("RGB").resize((w, h)), (i * w, 0))

        def coordinates(pr):
            uv = self.get(pr.attributes.TEXCOORD_0).copy()
            uv[:, 0] = (uv[:, 0] + sources.index(images[pr.material])) / len(sources)
            return uv

        return atlas, coordinates
