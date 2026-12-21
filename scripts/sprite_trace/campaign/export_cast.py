"""Retarget campaign motions and export one named GLB per bank."""

import argparse
import importlib
from pathlib import Path

import arsenal
import roster
from clips import Export, actors, getrows, mix, np, pose, shared
from equipment import Equipment


def template(who):
    if who == "sherif":
        return "Sherif"
    if who[-2:].isdigit():
        return who[:-2] + "03"
    return who


def motion(who, name, k, n):
    if who in actors:
        return pose(who, name, k, n)
    key = template(who)
    family = roster.banks[who][0][0]
    module = (
        "merry"
        if key.startswith(("RobinTown", "MerryMan"))
        else "civilian"
        if family == "civilians" and key != "Sherif"
        else "soldier"
    )
    gear = "none"
    base = None
    if name in shared:
        series = shared[name]
        idx = (len(series) - 1) * k / max(n - 1, 1)
        l = int(idx)
        base = mix(series[l][:2], series[min(len(series) - 1, l + 1)][:2], idx - l)
        gear = series[round(idx)][2]
    if (
        key in ["RobinTown", "MerryManBow"]
        and "Bow" in name
        and not isinstance(gear, tuple)
    ):
        for other in shared:
            if other in name and "Bow" in other:
                seq = shared[other]
                gear = seq[round((len(seq) - 1) * k / max(n - 1, 1))][2]
                break
    R, r = importlib.import_module(module).pose(who, name, k, n, base)
    return R, r, gear


def fix(e):
    doc = e.doc
    for j, nd in enumerate(doc.nodes):
        if nd.skin is not None and j in e.parent:
            doc.nodes[e.parent[j]].children.remove(j)
            doc.scenes[0].nodes.append(j)
    for pr in doc.meshes[0].primitives:
        if pr.attributes.JOINTS_0 is not None:
            # Zero influences must carry joint zero for glTF interoperability.
            idx = pr.attributes.JOINTS_0
            joints = e.m.get(idx).copy()
            unused = e.m.get(pr.attributes.WEIGHTS_0) == 0
            if (joints[unused] != 0).any():
                joints[unused] = 0
                acc = doc.accessors[idx]
                view = doc.bufferViews[acc.bufferView]
                if view.byteStride:
                    raise ValueError("Interleaved skin attributes are unsupported")
                start = (view.byteOffset or 0) + (acc.byteOffset or 0)
                e.binary[start : start + joints.nbytes] = joints.tobytes()
        if pr.attributes.TANGENT is None:
            continue
        t = e.m.get(pr.attributes.TANGENT).copy()
        n = e.m.get(pr.attributes.NORMAL)
        bad = np.where(np.linalg.norm(t[:, :3], axis=1) < 0.01)[0]
        if len(bad):
            for i in bad:
                v = np.cross(n[i], np.eye(3)[np.argmin(abs(n[i]))])
                t[i, :3] = v / np.linalg.norm(v)
            pr.attributes.TANGENT = e.acc(t, target=34962)


def rig_path(who):
    if who == "RobinHood":
        return Path("../robin-colors/Robin-Sculpt.glb")
    for root in ("renewal/jobs", "jobs"):
        for filename in ("rig.glb", "local.glb"):
            p = Path(root, who, filename)
            if p.is_file():
                return p
    raise FileNotFoundError(f"No rig found for {who}")


def build(who, output):
    if who.startswith("Knight"):
        from knight import Knight

        rider = Knight(int(who[-2:]))
        for row in getrows(who):
            rider.action(row)
        rider.export(output)
        return

    key = template(who)
    e = Export(key, rig_path(key))
    e.who = who
    fix(e)
    if key != who and who[-2:].isdigit():
        from io import BytesIO

        from grade import tint

        b = BytesIO()
        tint(e.m.pic, who).save(b, "JPEG", quality=96, subsampling=0)
        p = e.doc.meshes[0].primitives[0]
        tex = e.doc.materials[p.material].pbrMetallicRoughness.baseColorTexture.index
        image = e.doc.images[e.doc.textures[tex].source]
        buf = e.doc.bufferViews[image.bufferView]
        if b.tell() <= buf.byteLength:
            e.binary[buf.byteOffset : buf.byteOffset + b.tell()] = b.getvalue()
            buf.byteLength = b.tell()
        else:
            e.binary.extend(bytes(-len(e.binary) % 4))
            buf.byteOffset = len(e.binary)
            buf.byteLength = b.tell()
            e.binary.extend(b.getvalue())
        image.mimeType = "image/jpeg"
    e.equipment = Equipment(e) if who in actors else arsenal.Arsenal(e)
    for row in getrows(who):
        e.action(row, motion)
    e.export(output)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "banks", nargs="*", help="Exact bank names from the profile configuration"
    )
    parser.add_argument(
        "--all", action="store_true", help="Export every configured bank"
    )
    parser.add_argument("--output", type=Path, default=Path("models"))
    args = parser.parse_args()
    if bool(args.banks) == args.all:
        parser.error("Specify bank names or --all")
    unknown = set(args.banks) - roster.banks.keys()
    if unknown:
        parser.error(f"Unknown banks: {sorted(unknown)}")
    for who in sorted(roster.banks) if args.all else args.banks:
        build(who, args.output)


if __name__ == "__main__":
    main()
