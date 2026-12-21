"""Bake the Lincoln editor's default exterior. Run with Python, numpy and Pillow."""
from collections import defaultdict
from hashlib import sha256
from io import BytesIO
import json
import math
from pathlib import Path
import struct

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
LIB = ROOT / "level-editor/library"
OUT = ROOT / "output/third-person"
LIMIT, PAD = 4096, 3


class Model:
    """Lincoln model.glb uses packed accessors, including shared external buffers."""

    def __init__(self, source):
        path = LIB / source["model"]
        self.folder = path.parent
        data = path.read_bytes()
        if sha256(data).hexdigest() != source["model_sha256"]:
            raise ValueError(f"Stale model {path}")
        size, = struct.unpack_from("<I", data, 12)
        self.doc = json.loads(data[20:20+size])
        self.buffers = [memoryview(data)[28+size:]]
        self.buffers.extend((self.folder / b["uri"]).read_bytes()
                            for b in self.doc.get("buffers", [])[1:])

    def view(self, index):
        v = self.doc["bufferViews"][index]
        assert "byteStride" not in v
        start = v.get("byteOffset", 0)
        return self.buffers[v["buffer"]][start:start+v["byteLength"]]

    def array(self, index):
        a = self.doc["accessors"][index]
        dtype = {5123: "<u2", 5125: "<u4", 5126: "<f4"}[a["componentType"]]
        width = {"SCALAR": 1, "VEC2": 2, "VEC3": 3}[a["type"]]
        return np.frombuffer(self.view(a["bufferView"]), dtype, a["count"] * width,
                             a.get("byteOffset", 0)).reshape(-1, width)

    def texture(self, index, textures):
        m = self.doc["materials"][index]
        ref = m["pbrMetallicRoughness"]["baseColorTexture"]
        image = self.doc["images"][self.doc["textures"][ref["index"]]["source"]]
        data = ((self.folder / image["uri"]).read_bytes() if "uri" in image
                else bytes(self.view(image["bufferView"])))
        mask = m.get("alphaMode") == "MASK"
        key = sha256(data).digest(), mask
        if key not in textures:
            textures[key] = (Image.open(BytesIO(data)).size, data)
        return key

    def primitives(self, index):
        node = self.doc["nodes"][index]
        extra = node.get("extras", {})
        # No reveal triggers are active at startup.
        if (extra.get("default_hidden") or extra.get("reveal_show_when_applied")
                or extra.get("reveal_material_state") == "revealed"):
            return
        assert not {"matrix", "scale", "translation", "rotation"}.intersection(node)
        if "mesh" in node:
            yield from self.doc["meshes"][node["mesh"]]["primitives"]
        for child in node.get("children", []):
            yield from self.primitives(child)


def geometry(model, primitive, offset):
    assert primitive.get("mode", 4) == 4
    attr = primitive["attributes"]
    indices = model.array(primitive["indices"]).reshape(-1, 3).astype("<u4")
    # Meshes below the map wrapper, including bare terrain, are Z-up.
    vertices = np.empty((model.doc["accessors"][attr["POSITION"]]["count"], 8), "<f4")
    pos, normal = vertices[:, :3], vertices[:, 3:6]
    pos[:] = model.array(attr["POSITION"])[:, [0, 2, 1]] * (1, 1, -1) + offset
    # Drop collapsed faces before camera ray tests see them.
    a, b, c = pos[indices.T]
    indices = indices[np.any(np.cross(b-a, c-a) != 0, axis=1)]
    if "NORMAL" in attr:
        normal[:] = model.array(attr["NORMAL"])[:, [0, 2, 1]] * (1, 1, -1)
    else:
        normal.fill(0)
        a, b, c = pos[indices.T]
        faces = np.cross(b-a, c-a)
        for corner in indices.T:
            np.add.at(normal, corner, faces)
    lengths = np.linalg.norm(normal, axis=1)
    assert np.all(lengths > 0)
    normal /= lengths[:, None]
    uv = model.array(attr["TEXCOORD_0"])
    if uv.min() < -0.001 or uv.max() > 1.001:
        print("UV overhang", model.folder.name, uv.min(), uv.max())
    vertices[:, 6:] = uv.clip(0, 1)
    return vertices, indices


def courtyard_joinery(asset, textures, chunks):
    """Add relief to the blank courtyard-facing walls of two outbuildings."""
    # End points on the published facades in editor scene space, left to
    # right when viewed from the courtyard. Heights start at the paving.
    walls = {
        "lincoln-southeast-lean-to": [
            ((2359, 2904.6), (2326, 2976.1), 68, True),
            ((2429, 2934.2), (2359, 2904.6), 68, False),
        ],
        "lincoln-south-wall-thatched-store": [
            ((2264.5, 3000.5), (2156.5, 3033.6), 72, True),
            ((2156.5, 3033.6), (2207, 3191.4), 85, False),
        ],
    }
    if asset not in walls:
        return

    rng = np.random.default_rng(42)
    for start, end, height, doorway in walls[asset]:
        origin = np.array([start[0], 268.6, start[1]])
        right = np.array([end[0], 268.6, end[1]]) - origin
        width = np.linalg.norm(right)
        right /= width
        up = np.array([0., 1., 0.])
        out = np.cross(right, up)

        def timber(x, y, depth, length, thickness, angle=0, shade=1.):
            # Longitudinal grain runs down each beam, including the braces.
            key = (f"oak-{shade}", False)
            if key not in textures:
                grain = rng.normal(0, 0.13, (64, 1)) + rng.normal(0, 0.06, (64, 256))
                rgb = (1 + grain[:, :, None]) * [105, 74, 46] * shade
                stream = BytesIO()
                Image.fromarray(rgb.clip(0, 255).astype("u1")).save(stream, "PNG")
                textures[key] = ((256, 64), stream.getvalue())
            center = origin + right*x + up*y + out*depth
            axes = [(right*math.cos(angle) + up*math.sin(angle))*length/2,
                    (up*math.cos(angle) - right*math.sin(angle))*thickness/2,
                    out*thickness/2]
            vertices, indices = [], []
            for axis in range(3):
                for sign in (-1, 1):
                    face = axes[axis]*sign
                    normal = face/np.linalg.norm(face)
                    u, v = axes[(axis+1)%3], axes[(axis+2)%3]*sign
                    base = len(vertices)
                    for a, b in ((-1,-1),(1,-1),(1,1),(-1,1)):
                        uv = (a,b) if axis != 1 else (b,a)
                        vertices.append([*(center+face+u*a+v*b), *normal,
                                         (uv[0]+1)/2, (uv[1]+1)/2])
                    indices.extend((base,base+1,base+2,base,base+2,base+3))
            chunks.append((key, np.array(vertices, "<f4"), np.array(indices, "<u4")))

        for x in (2, width-2):
            timber(x, height/2, 1, height, 5, math.pi/2)
        for y in (5, height-3):
            timber(width/2, y, 1, width, 5)
        for side in (-1, 1):
            timber(width/2+side*(width/2-10), height-11, 1, 22, 3.5, -side*math.pi/4)
        mid = width/2
        if doorway:
            for i in range(8):
                timber(mid+(i-3.5)*4, 28, 1, 56, 3.8, math.pi/2, .65)
            for x in (mid-18, mid+18):
                timber(x, 29, 3, 58, 4, math.pi/2)
            for y in (10, 46, 58):
                timber(mid, y, 4, 40 if y == 58 else 32, 4)
            timber(mid, 28, 4, 43, 3.5, math.pi/4)
        else:
            for x in (width*.32, width*.68):
                for i in range(5):
                    timber(x+(i-2)*4, 42, 1, 26, 3.9, math.pi/2, .45)
                for y in (28, 56):
                    timber(x, y, 3, 25, 4)
                for dx in (-11, 11):
                    timber(x+dx, 42, 2, 26, 3, math.pi/2)


def collect():
    scene = json.loads((LIB / "scenes/lincoln.rhlos-map.json").read_bytes())
    angle = math.radians(scene["camera"]["elevation_deg"])
    sources = {s["id"]: s for s in scene["assetSources"]}
    ground, = scene["sceneAssets"]
    textures, placements = {}, []
    for placement in [None, *scene["placements"]]:
        if placement and placement.get("hidden"):
            continue
        chunks = []
        for asset in placement["assets"] if placement else [ground["id"]]:
            source = sources[asset] if placement else ground
            model = Model(source)
            doc = model.doc
            root, = doc["scenes"][doc["scene"]]["nodes"]
            if placement:
                group, = doc["nodes"][root]["children"]
                parts = doc["nodes"][group]["children"]
                descriptor = json.loads((LIB / source["descriptor"]).read_bytes())
                defaults = {p["node"]: p for p in descriptor["parts"]}
            else:
                parts = [root]
            for part in parts:
                offset = (0, 0, 0)
                if placement:
                    name = doc["nodes"][part]["name"]
                    override = placement.get("parts", {}).get(name, {})
                    if override.get("hidden", defaults[name].get("default_hidden")):
                        continue
                    transforms = [placement["transform"]]
                    if "transform" in override:
                        transforms.append(override["transform"])
                    assert all(t["rot_deg"] == 0 for t in transforms)
                    offset = (sum(t["dx"] for t in transforms),
                              sum(t["dz"] for t in transforms) / math.cos(angle),
                              sum(t["dy"] for t in transforms) / math.sin(angle))
                for primitive in model.primitives(part):
                    vertices, indices = geometry(model, primitive, offset)
                    if len(indices):
                        key = model.texture(primitive["material"], textures)
                        chunks.append((key, vertices, indices))
            courtyard_joinery(asset, textures, chunks)
        if chunks:
            placements.append(chunks)
    print(len(placements), "renderable placements,", len(textures), "unique textures")
    return placements, textures


def pack(textures, scale):
    # Height-sorted shelves. Keep the terrain on its own full-resolution page.
    pages, layout = [], {}
    ground = next(iter(textures))
    pages.append(textures[ground][0])
    layout[ground] = (0, 0, 0, *pages[0])
    tiles = []
    for key, ((w, h), _) in textures.items():
        if key == ground:
            continue
        # Preserve native resolution on doors, props, facades and small roof
        # planes. Only large images share the remainder of the atlas budget.
        factor = min(1.0 if max(w,h)<=1024 else scale, (LIMIT-2*PAD)/max(w, h))
        tiles.append((max(1, round(h*factor)), max(1, round(w*factor)), key))
    x = y = row = LIMIT
    for h, w, key in sorted(tiles, reverse=True):
        if x+w+2*PAD > LIMIT:
            x, y, row = 0, y+row, h+2*PAD
        if y+row > LIMIT:
            pages.append((0, 0))
            y = 0
        layout[key] = (len(pages)-1, x+PAD, y+PAD, w, h)
        x += w+2*PAD
        pages[-1] = max(pages[-1][0], x), y+row
    return pages, layout


def bake(textures):
    scale = 1.0
    while True:
        pages, layout = pack(textures, scale)
        size = sum(w*h*4 for w, h in pages)
        if size < 760_000_000 or scale < 0.45:
            break
        scale *= 0.97 * math.sqrt(760_000_000 / size)
    print("scale", scale, "pages", pages, "decoded bytes", size)
    for index, dimensions in enumerate(pages):
        page = Image.new("RGBA", dimensions)
        for key, (number, x, y, w, h) in layout.items():
            if number != index:
                continue
            image = Image.open(BytesIO(textures[key][1])).convert("RGBA")
            # Opaque materials store observation confidence in alpha.
            if not key[1]:
                image.putalpha(255)
            image = image.resize((w, h), Image.Resampling.LANCZOS)
            if index:
                image = Image.fromarray(np.pad(np.asarray(image),
                    ((PAD, PAD), (PAD, PAD), (0, 0)), mode="edge"))
                x, y = x-PAD, y-PAD
            page.paste(image, (x, y))
        page.save(OUT / f"tex{index}.png", compress_level=2)
        print("wrote texture", index)
    return pages, layout


def main():
    OUT.mkdir(exist_ok=True, parents=True)
    placements, textures = collect()
    pages, layout = bake(textures)
    count = triangles = 0
    with (OUT / "lincoln.bin").open("wb") as file:
        file.write(bytes(4))
        for chunks in placements:
            batches = defaultdict(list)
            for key, vertices, indices in chunks:
                page, x, y, w, h = layout[key]
                vertices[:, 6:] = (vertices[:, 6:] * (w, h) + (x, y)) / pages[page]
                batches[page].append((vertices, indices))
            for page, meshes in batches.items():
                nv = sum(len(v) for v, _ in meshes)
                ni = sum(i.size for _, i in meshes)
                file.write(struct.pack("<III", nv, ni, page))
                for vertices, _ in meshes:
                    file.write(vertices.tobytes())
                base = 0
                for vertices, indices in meshes:
                    file.write((indices + base).astype("<u4").tobytes())
                    base += len(vertices)
                count += 1
                triangles += ni // 3
        file.seek(0)
        file.write(struct.pack("<I", count))
    print(count, "batches,", triangles, "triangles")


if __name__ == "__main__":
    main()
