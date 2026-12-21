"""Bake campaign exteriors with NumPy, Pillow, SciPy and Node.js.

Use the editor pipeline's meshoptimizer dependency or install it locally with
npm install --prefix output/third-person --no-save meshoptimizer@1.3.0
"""
import argparse
from collections import defaultdict
from hashlib import sha256
from io import BytesIO
import json
import math
from pathlib import Path
import struct
import subprocess

import numpy as np
from PIL import Image
from scipy.spatial.transform import Rotation

if __package__:
    from .wall_uv import stitch_walls
else:
    from wall_uv import stitch_walls

ROOT = Path(__file__).resolve().parents[2]
LIB = ROOT / "level-editor/library"
OUT = ROOT / "output/third-person/maps"
CAMPAIGN = (
    "croisement01", "croisement02", "croisement03", "derby", "leicester",
    "lincoln", "nottingham", "sherwood", "york",
)
LIMIT, PAD = 4096, 3

# The editor stores compressed geometry in the GLB and reserves buffer 1
# for the decoded views. Decode one model at a time with the editor's codec.
MESHOPT = """
import {readFileSync} from "node:fs";
import {MeshoptDecoder} from "meshoptimizer/decoder";
await MeshoptDecoder.ready;
const data = readFileSync(0);
const end = 20 + data.readUInt32LE(12);
const doc = JSON.parse(data.toString("utf8", 20, end));
const bin = data.subarray(end + 8);
const result = Buffer.alloc(doc.buffers[1].byteLength);
for (const view of doc.bufferViews) {
    if (view.buffer !== 1) continue;
    const ext = view.extensions.KHR_meshopt_compression;
    if (ext.buffer !== 0) throw Error("Expected embedded meshopt data");
    const start = ext.byteOffset ?? 0;
    const dest = view.byteOffset ?? 0;
    MeshoptDecoder.decodeGltfBuffer(result.subarray(dest, dest + view.byteLength),
        ext.count, ext.byteStride, bin.subarray(start, start + ext.byteLength),
        ext.mode, ext.filter);
}
process.stdout.write(result);
"""


def physical_foliage(material):
    return (material.get("alphaMode") == "MASK"
            and material.get("extras", {}).get("foliage_physical_opacity", False))


class Model:
    """Read editor GLBs, including shared external buffers."""

    def __init__(self, source):
        path = LIB / source["model"]
        self.folder = path.parent
        data = path.read_bytes()
        if sha256(data).hexdigest() != source["model_sha256"]:
            raise ValueError(f"Stale model {path}")
        size, = struct.unpack_from("<I", data, 12)
        self.doc = json.loads(data[20:20+size])
        self.buffers = [memoryview(data)[28+size:]]
        for buffer in self.doc.get("buffers", [])[1:]:
            if buffer.get("extensions", {}).get("KHR_meshopt_compression", {}).get("fallback"):
                pipeline = ROOT / "level-editor/pipeline"
                cwd = pipeline if (pipeline / "node_modules/meshoptimizer").exists() else OUT.parent
                decoded = subprocess.check_output(
                    ["node", "--input-type=module", "-e", MESHOPT], input=data, cwd=cwd)
                if len(decoded) != buffer["byteLength"]:
                    raise ValueError(f"Truncated meshopt buffer in {path}")
                self.buffers.append(memoryview(decoded))
            else:
                self.buffers.append((self.folder / buffer["uri"]).read_bytes())

    def view(self, index):
        v = self.doc["bufferViews"][index]
        start = v.get("byteOffset", 0)
        return self.buffers[v["buffer"]][start:start+v["byteLength"]]

    def array(self, index):
        a = self.doc["accessors"][index]
        dtype = {5123: "<u2", 5125: "<u4", 5126: "<f4"}[a["componentType"]]
        width = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4}[a["type"]]
        view = a["bufferView"]
        item = np.dtype(dtype).itemsize
        stride = self.doc["bufferViews"][view].get("byteStride", width * item)
        values = np.ndarray((a["count"], width), dtype, self.view(view),
                            a.get("byteOffset", 0), (stride, item))
        if a.get("normalized"):
            return values.astype("<f4") / np.iinfo(dtype).max
        return values

    def texture(self, index, textures):
        m = self.doc["materials"][index]
        pbr = m["pbrMetallicRoughness"]
        ref = pbr.get("baseColorTexture", m.get("emissiveTexture"))
        if ref is None:
            color = tuple(round(c * 255) for c in pbr["baseColorFactor"])
            stream = BytesIO()
            Image.new("RGBA", (1, 1), color).save(stream, "PNG")
            data = stream.getvalue()
            key = sha256(data).digest(), False, False
            textures[key] = ((1, 1), data)
            return key
        texture = self.doc["textures"][ref["index"]]
        for ext in ("EXT_texture_webp", "EXT_texture_avif"):
            texture = texture.get("extensions", {}).get(ext, texture)
        image = self.doc["images"][texture["source"]]
        data = ((self.folder / image["uri"]).read_bytes() if "uri" in image
                else bytes(self.view(image["bufferView"])))
        mask = m.get("alphaMode") == "MASK"
        key = sha256(data).digest(), mask, physical_foliage(m)
        if key not in textures:
            textures[key] = (Image.open(BytesIO(data)).size, data)
        return key

    def primitives(self, index, parent):
        node = self.doc["nodes"][index]
        extra = node.get("extras", {})
        # No reveal triggers are active at startup.
        if (extra.get("default_hidden") or extra.get("reveal_show_when_applied")
                or extra.get("reveal_material_state") == "revealed"):
            return
        if "matrix" in node:
            local = np.array(node["matrix"]).reshape(4, 4).T
        else:
            local = np.eye(4)
            if "rotation" in node:
                local[:3, :3] = Rotation.from_quat(node["rotation"]).as_matrix()
            local[:3, :3] *= node.get("scale", 1)
            local[:3, 3] = node.get("translation", 0)
        transform = parent @ local
        if "mesh" in node:
            instances = node.get("extensions", {}).get("EXT_mesh_gpu_instancing")
            for primitive in self.doc["meshes"][node["mesh"]]["primitives"]:
                yield primitive, transform, instances
        for child in node.get("children", []):
            yield from self.primitives(child, transform)


def geometry(model, primitive, transform, instances):
    assert primitive.get("mode", 4) == 4
    attr = primitive["attributes"]
    positions = model.array(attr["POSITION"])
    normals = model.array(attr["NORMAL"]) if "NORMAL" in attr else None
    uv = model.array(attr["TEXCOORD_0"]) if "TEXCOORD_0" in attr else None
    indices = (model.array(primitive["indices"]).astype("<u4") if "indices" in primitive
               else np.arange(len(positions), dtype="<u4")).reshape(-1, 3)
    if instances:
        # Expand the leaf clusters before applying the parent transform. The
        # static format uses the material's cutout on both sides of each leaf.
        attrs = instances["attributes"]
        shifts = model.array(attrs["TRANSLATION"])
        scales = model.array(attrs["SCALE"])
        rotations = Rotation.from_quat(model.array(attrs["ROTATION"])).as_matrix()
        bases = np.arange(len(shifts), dtype="<u4") * len(positions)
        indices = (indices + bases[:, None, None]).reshape(-1, 3)
        positions = (positions * scales[:, None, :]) @ rotations.transpose(0, 2, 1)
        positions = (positions + shifts[:, None, :]).reshape(-1, 3)
        normals = (normals / scales[:, None, :]) @ rotations.transpose(0, 2, 1)
        normals = normals.reshape(-1, 3)
        uv = np.tile(uv, (len(shifts), 1))
    vertices = np.empty((len(positions), 8), "<f4")
    pos, normal = vertices[:, :3], vertices[:, 3:6]
    linear = transform[:3, :3]
    pos[:] = positions @ linear.T + transform[:3, 3]
    # Drop collapsed faces before camera ray tests see them.
    a, b, c = pos[indices.T]
    indices = indices[np.any(np.cross(b-a, c-a) != 0, axis=1)]
    if normals is not None:
        normal[:] = normals @ np.linalg.inv(linear)
    else:
        normal.fill(0)
        a, b, c = pos[indices.T]
        faces = np.cross(b-a, c-a)
        for corner in indices.T:
            np.add.at(normal, corner, faces)
    if uv is not None and physical_foliage(model.doc["materials"][primitive["material"]]):
        vertices[:, 6:] = uv
    elif uv is not None:
        if uv.min() < -0.001 or uv.max() > 1.001:
            print("UV overhang", model.folder.name, uv.min(), uv.max())
        vertices[:, 6:] = uv.clip(0, 1)
    else:
        vertices[:, 6:] = 0.5
    lengths = np.linalg.norm(normal, axis=1)
    if np.any(lengths == 0):
        used, indices = np.unique(indices, return_inverse=True)
        vertices = vertices[used]
        normal = vertices[:, 3:6]
        lengths = lengths[used]
    assert np.all(lengths > 0)
    normal /= lengths[:, None]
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
            key = (f"oak-{shade}", False, False)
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


def collect(map_name):
    scene = json.loads((LIB / "scenes" / f"{map_name}.rhlos-map.json").read_bytes())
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
            # Drawbridge appearances share one GLB. Use the base exterior.
            ref = source if "model" in source else next(
                a for a in source["appearances"] if a["state"] == "base")
            model = Model(ref)
            doc = model.doc
            root, = doc["scenes"][doc["scene"]]["nodes"]
            if placement:
                group, = doc["nodes"][root]["children"]
                parts = doc["nodes"][group]["children"]
                descriptor = json.loads((LIB / source["descriptor"]).read_bytes())
                defaults = {p["node"]: p for p in descriptor["parts"]}
            elif doc["nodes"][root].get("name") == "map":
                parts = doc["nodes"][root]["children"]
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
                # Both bare terrain and the children of the map wrapper are Z-up.
                world = np.array([[1., 0, 0, 0], [0, 0, 1, 0],
                                  [0, -1, 0, 0], [0, 0, 0, 1]])
                world[:3, 3] = offset
                for primitive, transform, instances in model.primitives(part, world):
                    vertices, indices = geometry(model, primitive, transform, instances)
                    if len(indices):
                        key = model.texture(primitive["material"], textures)
                        chunks.append((key, vertices, indices))
            courtyard_joinery(asset, textures, chunks)
        if chunks:
            placements.append(chunks)
    print(len(placements), "renderable placements,", len(textures), "unique textures")
    return placements, textures


def pad_foliage(placements, textures):
    """Preserve clamp-to-edge sampling without clipping individual leaf UVs."""
    groups = defaultdict(list)
    for chunks in placements:
        for key, vertices, _ in chunks:
            if key[2]:
                groups[key].append(vertices[:, 6:])
    for key, arrays in groups.items():
        size, data = textures[key]
        lo = np.minimum(0, np.min([uv.min(0) for uv in arrays], axis=0))
        hi = np.maximum(1, np.max([uv.max(0) for uv in arrays], axis=0))
        left, top = np.ceil(-lo * size).astype(int)
        right, bottom = np.ceil((hi - 1) * size).astype(int)
        if not (left or top or right or bottom):
            continue
        image = np.asarray(Image.open(BytesIO(data)).convert("RGBA"))
        padded = Image.fromarray(np.pad(
            image, ((top, bottom), (left, right), (0, 0)), mode="edge"))
        for uv in arrays:
            uv[:] = (uv * size + (left, top)) / padded.size
        stream = BytesIO()
        padded.save(stream, "PNG", compress_level=1)
        textures[key] = (padded.size, stream.getvalue())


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
        native = max(w, h) <= 1024 or key[2]
        factor = min(1.0 if native else scale, (LIMIT-2*PAD)/max(w, h))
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


def bake(textures, output):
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
        page.save(output / f"tex{index}.png", compress_level=2)
        print("wrote texture", index)
    return pages, layout


def bake_map(map_name):
    print(f"Baking {map_name}", flush=True)
    output = OUT / map_name
    output.mkdir(exist_ok=True, parents=True)
    placements, textures = collect(map_name)
    pad_foliage(placements, textures)
    stitch_walls(placements, textures)
    pages, layout = bake(textures, output)
    count = triangles = 0
    with (output / "world.bin").open("wb") as file:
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
    print(map_name, count, "batches,", triangles, "triangles", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("maps", nargs="*", metavar="MAP",
                        help="maps to bake (default: all campaign maps)")
    maps = parser.parse_args().maps or CAMPAIGN
    for map_name in maps:
        if map_name not in CAMPAIGN:
            parser.error(f"unknown campaign map {map_name!r}, choose from {', '.join(CAMPAIGN)}")
    for map_name in maps:
        bake_map(map_name)


if __name__ == "__main__":
    main()
