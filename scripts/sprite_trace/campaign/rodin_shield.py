"""Fit an upright single-mesh Rodin GLB to Soldier A's animated shield socket."""

import argparse
from io import BytesIO
from pathlib import Path

import numpy as np
from merge_poses import read_glb, values, write_glb
from PIL import Image

from arsenal import livery


def recolor(raw, grade):
    if grade == 3:
        return raw
    with Image.open(BytesIO(raw)) as im:
        rgb = np.array(im.convert("RGB"), dtype=np.float32)
    red, green, blue = rgb.transpose(2, 0, 1)
    strength = np.clip((red - np.maximum(green, blue) - 25) / 65, 0, 1)
    paint = np.array(livery[grade]) ** (1 / 2.2)
    if grade == 4:
        paint = np.array([0.84, 0.87, 0.91])
        cloth = np.clip((blue - 95) / 55, 0, 1) * np.clip((red - blue - 9) / 20, 0, 1)
        rgb *= 1 - 0.79 * cloth[:, :, None]
    target = red[:, :, None] * paint / 0.82
    rgb += (target - rgb) * strength[:, :, None]
    buf = BytesIO()
    Image.fromarray(rgb.clip(0, 255).astype("uint8")).save(buf, "PNG")
    return buf.getvalue()


def tangents(position, normal, uv, faces):
    """Accumulate UV derivatives and orthogonalize against the fitted normals."""
    a, b, c = faces.T
    ab, ac = position[b] - position[a], position[c] - position[a]
    u, v = uv[b] - uv[a], uv[c] - uv[a]
    det = u[:, 0] * v[:, 1] - u[:, 1] * v[:, 0]
    inverse = np.divide(1, det, out=np.zeros_like(det), where=abs(det) > 1e-10)
    tangent, bitangent = np.zeros_like(position), np.zeros_like(position)
    for vertex in (a, b, c):
        np.add.at(
            tangent,
            vertex,
            (ab * v[:, 1, None] - ac * u[:, 1, None]) * inverse[:, None],
        )
        np.add.at(
            bitangent,
            vertex,
            (ac * u[:, 0, None] - ab * v[:, 0, None]) * inverse[:, None],
        )
    tangent -= normal * (tangent * normal).sum(1, keepdims=True)
    missing = np.linalg.norm(tangent, axis=1) < 1e-8
    tangent[missing] = np.cross(
        normal[missing], np.eye(3)[np.argmin(abs(normal[missing]), axis=1)]
    )
    tangent /= np.linalg.norm(tangent, axis=1, keepdims=True)
    hand = np.where((np.cross(normal, tangent) * bitangent).sum(1) < 0, -1, 1)
    return np.column_stack((tangent, hand)).astype("<f4")


def fit(path, mesh, destination, angle):
    doc, data = read_glb(path)
    src, raw = read_glb(mesh)
    (node,) = src["nodes"]
    if set(node) - {"mesh", "name"}:
        raise ValueError("Apply object transforms before fitting")
    (source,) = src["meshes"][node["mesh"]]["primitives"]
    (target,) = [m for m in doc["meshes"] if m.get("name") == "Shield"]
    (pr,) = target["primitives"]
    if "COLOR_0" not in pr["attributes"]:
        raise ValueError("Expected the original vertex-colored shield")
    existing = doc["accessors"][pr["attributes"]["POSITION"]]
    low, high = np.array(existing["min"]), np.array(existing["max"])

    def append(blob):
        view = len(doc["bufferViews"])
        doc["bufferViews"].append(
            {"buffer": 0, "byteOffset": len(data), "byteLength": len(blob)}
        )
        data.extend(blob)
        data.extend(bytes(-len(data) % 4))
        return view

    def read(key):
        return np.frombuffer(
            values(src, raw, source["attributes"][key]), "<f4"
        ).reshape(-1, 3)

    c, s = np.cos(np.radians(angle)), np.sin(np.radians(angle))
    rotation = np.array([[c, 0, -s], [0, 1, 0], [s, 0, c]])
    pos = read("POSITION") @ rotation
    extent = np.ptp(pos, axis=0)
    if not (0.55 < extent[0] / extent[1] < 0.9 and extent[2] < extent[0] * 0.55):
        raise ValueError(f"Check shield orientation: {extent}")
    scale = (high - low) / extent
    # Preserve the thin panel and leave 4.5 cm for the gripping hand.
    scale[2] = scale[1]
    low[2] += 0.045
    pos = (pos - pos.min(0)) * scale + low
    normal = read("NORMAL") @ rotation / scale
    normal /= np.linalg.norm(normal, axis=1, keepdims=True)
    for key, arr in [
        ("POSITION", pos),
        ("NORMAL", normal),
        ("TEXCOORD_0", None),
        ("indices", None),
    ]:
        index = source[key] if key == "indices" else source["attributes"][key]
        acc = src["accessors"][index].copy()
        if arr is not None:
            arr = arr.astype("<f4")
            blob = arr.tobytes()
            acc.update(min=arr.min(0).tolist(), max=arr.max(0).tolist())
        elif key == "indices":
            view = src["bufferViews"][acc["bufferView"]]
            start = view.get("byteOffset", 0) + acc.get("byteOffset", 0)
            blob = raw[
                start : start + acc["count"] * {5123: 2, 5125: 4}[acc["componentType"]]
            ]
        else:
            blob = values(src, raw, index)
        acc.update(bufferView=append(blob), byteOffset=0)
        if key == "TEXCOORD_0":
            pr["attributes"][key] = pr["attributes"].pop("COLOR_0")
        dst = pr[key] if key == "indices" else pr["attributes"][key]
        doc["accessors"][dst] = acc

    uv = np.frombuffer(
        values(src, raw, source["attributes"]["TEXCOORD_0"]), "<f4"
    ).reshape(-1, 2)
    indices = doc["accessors"][pr["indices"]]
    view = doc["bufferViews"][indices["bufferView"]]
    faces = (
        np.frombuffer(
            data,
            dtype={5123: "<u2", 5125: "<u4"}[indices["componentType"]],
            offset=view["byteOffset"],
            count=indices["count"],
        )
        .reshape(-1, 3)
        .copy()
    )
    tangent = tangents(pos, normal, uv, faces)
    pr["attributes"]["TANGENT"] = len(doc["accessors"])
    doc["accessors"].append(
        {
            "bufferView": append(tangent.tobytes()),
            "componentType": 5126,
            "count": len(pos),
            "type": "VEC4",
        }
    )
    mat = src["materials"][source["material"]]
    mat.update(name="Shield", doubleSided=True)
    pbr = mat["pbrMetallicRoughness"]
    for slot in (
        pbr["baseColorTexture"],
        pbr["metallicRoughnessTexture"],
        mat["normalTexture"],
    ):
        image = src["images"][src["textures"][slot["index"]]["source"]].copy()
        view = src["bufferViews"][image["bufferView"]]
        start = view.get("byteOffset", 0)
        blob = raw[start : start + view["byteLength"]]
        if slot is pbr["baseColorTexture"] and path.stem[-1] != "3":
            blob = recolor(blob, int(path.stem[-1]))
            image["mimeType"] = "image/png"
        image["bufferView"] = append(blob)
        slot["index"] = len(doc["textures"])
        doc["textures"].append({"source": len(doc["images"])})
        doc["images"].append(image)
    doc["materials"][pr["material"]] = mat
    write_glb(destination, doc, data)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mesh", type=Path)
    parser.add_argument("--models", type=Path, default=Path("models"))
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--angle", type=float, default=0)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    for grade in (3, 0, 1, 2, 4, 5):
        name = f"Soldier A0{grade}.glb"
        fit(args.models / name, args.mesh, args.out / name, args.angle)
        print(name, flush=True)
