"""Convert campaign GLBs to native mesh, skin palette and texture banks."""

import argparse
import json
import re
import struct
from io import BytesIO
from pathlib import Path

import numpy as np
from PIL import Image
from scipy.spatial.transform import Rotation

OUTPUT = Path(__file__).resolve().parents[2] / "output"
SOURCE = OUTPUT / "cast"
DEST = OUTPUT / "third-person" / "cast"
SKIN = np.dtype([("joints", "<u4", 4), ("weights", "<f4", 4)])


class Model:
    """Read the embedded buffers of the cast's GLB 2.0 files."""

    def __init__(self, path):
        with path.open("rb") as stream:
            magic, version, size, length, kind = struct.unpack("<4sIII4s", stream.read(20))
            if (magic, version, size, kind) != (b"glTF", 2, path.stat().st_size, b"JSON"):
                raise ValueError(f"Invalid GLB header in {path}")
            self.doc = json.loads(stream.read(length))
            length, kind = struct.unpack("<I4s", stream.read(8))
            self.data = memoryview(stream.read(length))
            if kind != b"BIN\0" or len(self.data) != length:
                raise ValueError("Invalid binary chunk")
        self.nodes = self.doc["nodes"]
        self.skin, = self.doc["skins"]
        self.props = [i for i, n in enumerate(self.nodes) if "mesh" in n and "skin" not in n]
        self.bones = self.skin["joints"] + self.props

    def view(self, index):
        view = self.doc["bufferViews"][index]
        if "byteStride" in view:
            raise ValueError("Unexpected interleaved buffer")
        start = view.get("byteOffset", 0)
        return self.data[start:start + view["byteLength"]]

    def get(self, index):
        a = self.doc["accessors"][index]
        width = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}[a["type"]]
        dtype = {5121: "u1", 5123: "<u2", 5125: "<u4", 5126: "<f4"}[a["componentType"]]
        return np.frombuffer(self.view(a["bufferView"]), dtype, a["count"] * width,
                             a.get("byteOffset", 0)).reshape(-1, width)


VARIANTS = "KHR_materials_variants"


def variant_names(doc, family):
    """Use the GLB's ordered bank names, including nonzero first suffixes."""
    if not re.fullmatch(r"[a-zA-Z0-9 _-]+", family):
        raise ValueError(f"Invalid family name {family!r}")
    names = [entry["name"] for entry in doc["extensions"][VARIANTS]["variants"]]
    if (len(names) < 2 or len(set(names)) != len(names)
            or any(not re.fullmatch(re.escape(family) + r"[0-9]{2}", name) for name in names)):
        raise ValueError(f"Invalid variant names for {family}")
    return names


def material_index(doc, primitive, variant=None):
    """Resolve this primitive's mapping independently, falling back to its default."""
    index = primitive["material"]
    info = primitive.get("extensions", {}).get(VARIANTS)
    if variant is not None and info is not None:
        count = len(doc["extensions"][VARIANTS]["variants"])
        seen = set()
        for option in info["mappings"]:
            material = option["material"]
            if type(material) is not int or not 0 <= material < len(doc["materials"]):
                raise ValueError("Invalid variant material")
            for key in option["variants"]:
                if type(key) is not int or not 0 <= key < count or key in seen:
                    raise ValueError("Invalid or duplicate variant mapping")
                seen.add(key)
                if key == variant:
                    index = material
    return index


def material_for(doc, primitive, variant=None):
    index = material_index(doc, primitive, variant)
    return doc["materials"][index]["pbrMetallicRoughness"]


def geometry(model, variant=None):
    vertices, triangles, skins = [], [], []
    offset = 0
    body = None
    surfaces = []
    doc = model.doc
    for i, node in enumerate(model.nodes):
        if "mesh" not in node:
            continue
        for primitive in doc["meshes"][node["mesh"]]["primitives"]:
            attrs = primitive["attributes"]
            pos = model.get(attrs["POSITION"])
            normal = model.get(attrs["NORMAL"])
            normal = normal / np.linalg.norm(normal, axis=1, keepdims=True)
            material = material_for(doc, primitive, variant)
            if variant is not None and material.get("baseColorFactor", [1]*4) != [1]*4:
                raise ValueError("Shared cast requires color factors baked into its atlas")
            if "baseColorTexture" in material:
                if material["baseColorTexture"].get("texCoord", 0) != 0:
                    raise ValueError("Expected UV set 0")
                texture = doc["textures"][material["baseColorTexture"]["index"]]
                image = doc["images"][texture["source"]]
                span = slice(offset, offset + len(pos))
                if i not in model.props:
                    if body is not None:
                        raise ValueError("Expected one skinned body")
                    body = span
                surfaces.append((span, image["bufferView"]))
                color = np.column_stack((model.get(attrs["TEXCOORD_0"]), -np.ones(len(pos))))
            else:
                rgb = np.clip(model.get(attrs["COLOR_0"]), 0, 1)
                color = np.where(rgb <= .0031308, 12.92 * rgb, 1.055 * rgb ** (1 / 2.4) - .055)
            skin = np.zeros(len(pos), dtype=SKIN)
            if i in model.props:
                # A rigid prop is a one-weight mesh with an identity inverse bind.
                skin["joints"][:, 0] = model.bones.index(i)
                skin["weights"][:, 0] = 1
            else:
                skin["joints"] = model.get(attrs["JOINTS_0"])
                weights = model.get(attrs["WEIGHTS_0"])
                skin["weights"] = weights / weights.sum(axis=1, keepdims=True)
            indices = model.get(primitive["indices"]).ravel().astype("<u4")
            if primitive.get("mode", 4) != 4 or indices.size % 3 or indices.max() >= len(pos):
                raise ValueError("Invalid triangle list")
            triangles.append(indices + offset)
            vertices.append(np.column_stack((pos, normal, color)))
            skins.append(skin)
            offset += len(pos)
    if body is None:
        raise ValueError("Missing body texture")
    return (np.concatenate(vertices).astype("<f4"), np.concatenate(triangles),
            np.concatenate(skins), body, surfaces)


def atlas(model, vertices, body, surfaces):
    """Pack textured props beside the body without changing the bank format."""
    tiles = []
    for span, image in surfaces:
        with Image.open(BytesIO(model.view(image))) as source:
            limit = 1024 if span == body else 512
            source.thumbnail((limit, limit), Image.Resampling.LANCZOS)
            tiles.append((span, source.convert("RGBA")))
    if len(tiles) == 1:
        return tiles[0][1]
    result = Image.new("RGBA", (sum(t.width for _, t in tiles), max(t.height for _, t in tiles)))
    if max(result.size) > 4096:
        raise ValueError("Cast atlas exceeds renderer limit")
    x = 0
    for span, tile in tiles:
        result.paste(tile, (x, 0))
        # Sample only to the outermost texel centers at tile boundaries.
        uv = vertices[span, 6:8]
        uv[:] = (uv.clip(0, 1) * (np.array(tile.size) - 1) + (x + .5, .5)) / result.size
        x += tile.width
    return result


def animation(model, actions):
    """Evaluate every sprite key in one batch, resetting defaults between clips."""
    clips = {}
    count = 0
    for clip in model.doc["animations"]:
        meta = clip["extras"]
        key, length = meta["actionId"], len(meta["frames"])
        action = actions[clip["name"]]
        if (key, length) != (action["id"], action["poses"]) or not length or key in clips:
            raise ValueError(f"Roster mismatch for {clip['name']}")
        clips[key] = slice(count, count + length)
        count += length
    if len(clips) != len(actions):
        raise ValueError("Incomplete action set")

    tracks = {}
    for prop, default in (("translation", [0]*3), ("rotation", [0, 0, 0, 1]), ("scale", [1]*3)):
        rest = np.array([n.get(prop, default) for n in model.nodes], dtype=float)
        tracks[prop] = np.broadcast_to(rest, (count, *rest.shape)).copy()
    for clip in model.doc["animations"]:
        span = clips[clip["extras"]["actionId"]]
        time_index = clip["samplers"][0]["input"]
        times = model.get(time_index).ravel()
        if len(times) != span.stop - span.start + 1 or np.any(np.diff(times) < 0):
            raise ValueError(f"Unexpected time keys for {clip['name']}")
        for channel in clip["channels"]:
            sampler = clip["samplers"][channel["sampler"]]
            target = channel["target"]
            values = model.get(sampler["output"])
            if sampler["input"] != time_index or len(values) != len(times):
                raise ValueError("Channel does not match sprite keys")
            # The last key ends the final sprite's duration.
            tracks[target["path"]][span, target["node"]] = values[:-1]

    shape = (count, len(model.nodes), 4, 4)
    world = np.zeros(shape)
    rotation = Rotation.from_quat(tracks["rotation"].reshape(-1, 4)).as_matrix()
    world[:, :, :3, :3] = rotation.reshape(*shape[:2], 3, 3) * tracks["scale"][:, :, None, :]
    world[:, :, :3, 3] = tracks["translation"]
    world[:, :, 3, 3] = 1

    def visit(parent):
        for child in model.nodes[parent].get("children", []):
            world[:, child] = world[:, parent] @ world[:, child]
            visit(child)

    for root in model.doc["scenes"][model.doc.get("scene", 0)]["nodes"]:
        visit(root)
    # The simulation moves the actor to the other side of a ledge at a
    # specific action event. The GLB plays continuously in a fixed scene.
    # Rebase its poses at that event, keeping any sprite-only floor fit out
    # of the camera-independent 3D bank.
    anchors = [i for i, n in enumerate(model.nodes) if n.get("extras", {}).get("mapOrigin") is True]
    if anchors:
        if len(anchors) != 1 or "mesh" in model.nodes[anchors[0]]:
            raise ValueError("Expected a single empty map origin")
        world[:, :, :3, 3] -= world[:, anchors[0], None, :3, 3].copy()
    inverse = model.get(model.skin["inverseBindMatrices"]).reshape(-1, 4, 4).transpose(0, 2, 1)
    palette = world[:, model.bones].copy()
    palette[:, :len(inverse)] = palette[:, :len(inverse)] @ inverse
    return clips, palette, world


def align(model, actions, clips, palette, world, positions, skin):
    # All source rigs are Y up, in metres. Use one fixed origin for the
    # whole bank so leaps, crouches, falls and mounted motion retain height.
    names = {node["name"]: i for i, node in enumerate(model.nodes)}
    reference = "WaitingUpright" if "WaitingUpright" in actions else next(iter(actions))
    frame = clips[actions[reference]["id"]].start
    pose = world[frame]
    if "Destrier" in names:
        center = pose[names["Destrier"], :3, 3].copy()
        front, back = "Poll", "Destrier"
    else:
        center = pose[[names["LeftFoot"], names["RightFoot"]], :3, 3].mean(axis=0)
        front, back = "headfront", "Head"
    if reference == "WaitingUpright" and pose[names[front], 2, 3] <= pose[names[back], 2, 3]:
        raise ValueError("Unexpected facing")
    if reference == "BeingDead":
        center[:] = 0
    rows = palette[frame, skin["joints"], 1]
    y = np.einsum("vik,vk,vi->v", rows, np.column_stack((positions, np.ones(len(positions)))),
                  skin["weights"])
    center[1] = y.min()
    palette[:, :, :3, 3] -= center
    return reference, frame


def validate(path, vertices, indices, skin, clips, palette, body, frame):
    """Read using the consumer layout, including the column-major convention."""
    with path.open("rb") as f:
        v, i, b, c = struct.unpack("<4I", f.read(16))
        if (v, i, b, c) != (len(vertices), len(indices), palette.shape[1], len(clips)):
            raise ValueError("Invalid bank header")
        mesh = np.fromfile(f, "<f4", v * 9).reshape(v, 9)
        faces = np.fromfile(f, "<u4", i)
        weights = np.fromfile(f, SKIN, v)
        if not (np.array_equal(mesh, vertices) and np.array_equal(faces, indices)
                and np.array_equal(weights, skin) and np.isfinite(mesh).all()
                and np.allclose(np.linalg.norm(mesh[:, 3:6], axis=1), 1)
                and np.all(mesh[body, 8] == -1) and weights["joints"].max() < b
                and weights["weights"].min() >= 0 and np.allclose(weights["weights"].sum(1), 1)):
            raise ValueError("Invalid mesh or skin")
        for key, span in clips.items():
            action, n = struct.unpack("<II", f.read(8))
            if (action, n) != (key, span.stop - span.start):
                raise ValueError("Invalid clip header")
            matrices = np.fromfile(f, "<f4", n*b*16).reshape(n, b, 4, 4).swapaxes(-1, -2)
            if not np.isfinite(matrices).all() or not np.array_equal(matrices, palette[span]):
                raise ValueError(f"Invalid matrices for {action}")
            if span.start == frame:
                w = weights[body]
                blend = np.einsum("vijk,vi->vjk", matrices[0, w["joints"]], w["weights"])
                points = np.einsum("vij,vj->vi", blend[:, :3, :3], mesh[body, :3]) + blend[:, :3, 3]
                if abs(points[:, 1].min()) > 1e-4:
                    raise ValueError("Reference pose is off the ground")
        if f.read(1):
            raise ValueError("Trailing bytes")
    return points[:, 1].max()


def convert(bank, source, actions, *, destination=None):
    return write_bank(bank, Model(source), actions, destination or DEST, [bank])


def write_bank(bank, model, actions, destination, names):
    # The binary stores atlas UVs, so every option must yield the same tile layout.
    size = 0
    for i, name in enumerate(names):
        parts = geometry(model, i if len(names) > 1 else None)
        verts, _, _, span, surfaces = parts
        texture = atlas(model, verts, span, surfaces)
        if i == 0:
            vertices, indices, skin, body, _ = parts
            dimensions = texture.size
        elif texture.size != dimensions or not np.array_equal(vertices, verts):
            raise ValueError(f"Incompatible atlas layout for {name}")
        png = destination / (name + ".png")
        texture.save(png, compress_level=2)
        with Image.open(png) as result:
            if result.mode != "RGBA" or result.size != texture.size:
                raise ValueError("Invalid cast texture")
            result.verify()
        size += png.stat().st_size
    clips, palette, world = animation(model, actions)
    reference, frame = align(model, actions, clips, palette, world, vertices[body, :3], skin[body])
    palette = palette.astype("<f4")
    path = destination / (bank + ".bin")
    with path.open("wb") as stream:
        stream.write(struct.pack("<4I", len(vertices), len(indices), len(model.bones), len(clips)))
        for array in (vertices, indices, skin):
            stream.write(array.tobytes())
        for key, span in clips.items():
            stream.write(struct.pack("<II", key, span.stop - span.start))
            stream.write(palette[span].swapaxes(-1, -2).tobytes())
    height = validate(path, vertices, indices, skin, clips, palette, body, frame)
    print(f"{bank}: {len(model.bones)} bones, {len(clips)} clips, {len(palette)} frames, "
          f"{reference} {height:.3f} m", flush=True)
    return len(clips), len(palette), path.stat().st_size + size


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=SOURCE)
    parser.add_argument("--shared", type=Path, help="Directory of numbered variant GLBs")
    parser.add_argument("--destination", type=Path, default=DEST, help="Output cast directory")
    args = parser.parse_args()
    roster_path = args.source / "work" / "roster.json"
    if not roster_path.is_file():
        roster_path = args.source / "roster.json"
    roster = json.loads(roster_path.read_text())
    sources = {p.stem: p for p in (args.source / "models").rglob("*.glb")}
    dest = args.destination
    dest.mkdir(parents=True, exist_ok=True)
    index = dest / "variants.json"
    shared = {}
    totals = np.zeros(3, dtype=int)
    if args.shared:
        if any(dest.iterdir()):
            parser.error("Use an empty cast directory for the shared release")
        for path in sorted(args.shared.glob("*.glb")):
            family = path.stem
            model = Model(path)
            names = variant_names(model.doc, family)
            if family in roster or set(names) & shared.keys():
                raise ValueError(f"Conflicting family {family}")
            actions = roster[names[0]]["actions"]
            for name in names:
                if roster[name]["actions"] != actions:
                    raise ValueError(f"Different clip metadata for {name}")
                shared[name] = family
            totals += write_bank(family, model, actions, dest, names)
        if not shared:
            parser.error(f"No GLBs found in {args.shared}")
    available = sources.keys() | shared.keys()
    if available != roster.keys():
        raise ValueError(f"Bank mismatch: {available ^ roster.keys()}")
    for bank, entry in roster.items():
        if bank in shared:
            continue
        try:
            totals += convert(bank, sources[bank], entry["actions"], destination=dest)
        except Exception as error:
            raise RuntimeError(f"Failed converting {bank}") from error
    if shared:
        index.write_text(json.dumps(shared, indent=2, sort_keys=True) + "\n")
    else:
        index.unlink(missing_ok=True)
    print(f"Verified {len(roster)} banks, {totals[0]} clips, {totals[1]} frames, {totals[2]} bytes")


if __name__ == "__main__":
    main()
