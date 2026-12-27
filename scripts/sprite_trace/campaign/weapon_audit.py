"""Rank likely floating equipment and unsupported weapon tips for visual review.

Coordinates are native sprite pixels at the gameplay anchor. Grip distance is
measured in 3D to the nearest plausible handle, including either hand on long
poles. Report projected tips only where they clear the skeleton and are not
foreshortened. Foreground can conceal a wrong tip, so these are lower bounds,
not proof that a weapon was visible. The angular residual uses the nearest
thin silhouette at a comparable radius, with the predicted handle as pivot.
It can latch onto a limb. Blank fields mean insufficient evidence.

Run from the repository root with --models output/cast/models --output audit.csv.
Each pose gets at least one row, including clips without separate weapon meshes.
"""

import argparse
import csv
import json
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from scipy.ndimage import uniform_filter
from scipy.spatial.transform import Rotation

from batches import height, reference_height
from fidelity import load

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
from scripts.third_person.actors import Model, animation

WEAPONS = {
    "Pole",
    "Staff",
    "Sword",
    "Axe",
    "Bow",
    "Crossbow",
    "Mace",
    "Hatchet",
    "Club",
    "Flail",
    "Arrow",
    "Shield",
}
FIELDS = [
    "bank",
    "action",
    "frame",
    "weapon",
    "directions",
    "hand",
    "grip_gap_px",
    "attachment",
    "exposed_ends",
    "matched_angles",
    "mean_gap_px",
    "worst_gap_px",
    "direction",
    "end",
    "mean_angle_deg",
    "worst_angle_deg",
    "angle_direction",
]


def project(points, count):
    """Orthographic basis used for the campaign sprites, including extended rows."""
    angle = (8 - np.arange(count) % 16) * np.pi / 8
    c, s = np.cos(angle), np.sin(angle)
    tilt = np.deg2rad(33.0)
    mat = np.stack(
        [
            np.stack([c, 0 * s, s]),
            np.stack(
                [-s * np.sin(tilt), np.full(count, -np.cos(tilt)), c * np.sin(tilt)]
            ),
        ]
    )
    return np.einsum("...i,jid->...dj", points, mat)


def scale(model, bank):
    """Evaluate the same bind-pose height as the campaign rasterizer."""
    world = np.tile(np.eye(4), (len(model.nodes), 1, 1))

    def visit(i, parent):
        n = model.nodes[i]
        m = world[i]
        if "matrix" in n:
            m[:] = np.array(n["matrix"]).reshape(4, 4).T
        else:
            m[:3, :3] = Rotation.from_quat(
                n.get("rotation", [0, 0, 0, 1])
            ).as_matrix() * n.get("scale", 1)
            m[:3, 3] = n.get("translation", 0)
        m[:] = parent @ m
        for child in n.get("children", []):
            visit(child, m)

    for i in model.doc["scenes"][model.doc.get("scene", 0)]["nodes"]:
        visit(i, np.eye(4))
    inv = (
        model.get(model.skin["inverseBindMatrices"])
        .reshape(-1, 4, 4)
        .transpose(0, 2, 1)
    )
    y = (world[model.skin["joints"]] @ inv)[:, 1].astype("f")
    attrs = model.doc["meshes"][0]["primitives"][0]["attributes"]
    pos = model.get(attrs["POSITION"])
    w = model.get(attrs["WEIGHTS_0"]).astype("f")
    w /= w.sum(axis=1, keepdims=True)
    ys = np.einsum(
        "vij,vi,vj->v",
        y[model.get(attrs["JOINTS_0"])],
        w,
        np.column_stack([pos, np.ones(len(pos), "f")]),
    )
    return height(bank) / reference_height(model.doc["asset"].get("extras"), np.ptp(ys))


def geometry(model, index):
    """Local endpoints, pivot and allowed grip segment for a rigid prop."""
    node = model.nodes[index]
    kind = node["name"]
    vs = np.vstack(
        [
            model.get(pr["attributes"]["POSITION"])
            for pr in model.doc["meshes"][node["mesh"]]["primitives"]
        ]
    )
    axis = 2 if kind == "Crossbow" else 1
    v = vs[:, axis]
    ends = []
    for z in [v.min(), v.max()]:
        p = vs[np.abs(v - z) < 0.02 * np.ptp(v)].mean(0)
        p[axis] = z
        ends.append(p)
    # Bow tips lie behind its handle. The pivot stays on the grip.
    center = np.zeros(3)
    if kind == "Arrow" or "arrow" in kind.lower():
        center = np.mean(ends, axis=0)
    half = {"Pole": 0.44, "Staff": 0.44, "Crossbow": 0.23, "Shield": 0.17}.get(
        kind, 0.085
    )
    lo, hi = (
        (v.min(), v.max())
        if "arrow" in kind.lower()
        else (max(v.min(), -half * np.ptp(v)), min(v.max(), half * np.ptp(v)))
    )
    return np.array([*ends, center, np.eye(3)[axis] * lo, np.eye(3)[axis] * hi])


def samples(source, x, y):
    """Reuse the foreground cloud when several props overlap in a view."""
    mask = load(source)[1]
    v, u = np.nonzero(mask)
    # Thin appendages and isolated contours provide better direction cues
    # than dense clothing. Use the complete foreground for distance bounds.
    thin = uniform_filter(mask.astype("f"), 7, mode="constant")[v, u] < 0.55
    return u.astype("f") + x + 0.5, v.astype("f") + y + 0.5, thin


def exposure(screen, skeleton):
    """Reject collapsed or body-overlapping projections before decoding PNGs."""
    axes = screen[:2] - screen[2]
    reach = np.sum(axes**2, axis=-1)
    dist = screen[:2, None] - skeleton
    outside = np.min(np.sum(dist**2, axis=-1), axis=1) >= 25
    return np.where(outside & (reach >= 49), reach, 0.0)


def projected_errors(cloud, ends, pivot, reach):
    """Nearest foreground gaps and directional residuals for one native view."""
    x, y, thin = cloud
    if not len(x):
        return
    u, v = x - pivot[0], y - pivot[1]
    radius = u * u + v * v
    for end, length2 in enumerate(reach):
        if not length2:
            continue
        axis = ends[end] - pivot
        dx = x - ends[end, 0]
        dy = y - ends[end, 1]
        d2 = dx * dx + dy * dy
        valid = thin & (radius >= 0.5625 * length2) & (radius <= 1.5625 * length2)
        angle = None
        if valid.any():
            best = np.argmin(np.where(valid, d2, np.inf))
            delta = np.array([u[best], v[best]])
            angle = np.degrees(
                np.arctan2(abs(axis[0] * delta[1] - axis[1] * delta[0]), axis @ delta)
            )
        yield end, np.sqrt(d2.min()), angle


def audit(args, *, only=None):
    path, viewer, data = args
    bank = path.stem
    model = Model(path)
    props = {
        i: geometry(model, i)
        for i in model.props
        if model.nodes[i]["name"] in WEAPONS
        or "arrow" in model.nodes[i]["name"].lower()
    }
    clips = model.doc["animations"]
    manifest = data / "Characters" / (bank + ".rhs.d")
    profile = json.loads((manifest / "manifest.json").read_bytes())["profiles"][0]
    groups = {}
    for row in profile["rows"]:
        groups.setdefault(row["action"], []).append(row)
    actions = {
        a: {"id": rows[0]["action_id"], "poses": max(len(r["frames"]) for r in rows)}
        for a, rows in groups.items()
    }
    spans, _, world = animation(model, actions)
    names = {n["name"]: i for i, n in enumerate(model.nodes)}
    if props:
        px = scale(model, bank)
        xyz = world[:, :, :3, 3] * px
        body = xyz[:, model.skin["joints"]]
        hands = xyz[:, [names[s + "Hand"] for s in ("Right", "Left")]]
        forearms = xyz[:, [names[s + "ForeArm"] for s in ("Right", "Left")]]
        delta = hands - forearms
        palms = hands + 1.8 * delta / np.maximum(
            np.linalg.norm(delta, axis=2, keepdims=True), 1e-6
        )
        torso = xyz[
            :, [names[s] for s in ("Hips", "Spine02", "LeftShoulder", "RightShoulder")]
        ]
    result = []
    for clip in clips:
        action = clip["name"]
        if only is not None and action not in only:
            continue
        key = clip["extras"]["actionId"]
        span = spans[key]
        rows = groups[action]
        count = len(rows)
        cache = {}
        for i, k in enumerate(range(span.start, span.stop)):
            dirs = [row for row in rows if i < len(row["frames"])]
            common = {
                "bank": bank,
                "action": action,
                "frame": i,
                "directions": len(dirs),
            }
            visible = [j for j in props if np.any(world[k, j, :3, :3])]
            if not visible:
                result.append(
                    {**common, "attachment": "hidden" if props else "no_rigid_weapon"}
                )
                continue
            skeleton = project(body[k], count)
            for j in visible:
                kind = model.nodes[j]["name"]
                points = (props[j] @ world[k, j, :3, :3].T + world[k, j, :3, 3]) * px
                lo, hi = points[-2:]
                axis = hi - lo
                closest = (
                    lo
                    + np.clip((palms[k] - lo) @ axis / max(axis @ axis, 1e-8), 0, 1)[
                        :, None
                    ]
                    * axis
                )
                gaps = np.linalg.norm(closest - palms[k], axis=1)
                hand = int(gaps.argmin())
                gap = gaps[hand]
                near_body = np.linalg.norm(torso[k] - points[2], axis=1).min() < 10
                state = (
                    "hand"
                    if gap <= 4
                    else "possible_stow"
                    if near_body
                    else "check_gap"
                )
                if "arrow" in kind.lower() and gap > 4:
                    state = "loose_or_flying"
                screen = project(points[:3], count)
                reach = exposure(screen, skeleton)
                errors = []
                for row in dirs:
                    d = row["direction"]
                    if not (reach[0, d] or reach[1, d]):
                        continue
                    f = row["frames"][i]
                    x, y = [f["offset_" + t] - profile["center_" + t] for t in "xy"]
                    if (d, i) not in cache:
                        source = (
                            (viewer, bank, key, d, i, x, y)
                            if d < 16
                            else manifest / row["path"] / f["file"]
                        )
                        cache[d, i] = samples(source, x, y)
                    for end, g, a in projected_errors(
                        cache[d, i], screen[:2, d], screen[2, d], reach[:, d]
                    ):
                        errors.append((g, d, end, a))
                angles = [(a, d) for _, d, _, a in errors if a is not None]
                record = {
                    **common,
                    "weapon": kind,
                    "hand": ("R", "L")[hand],
                    "grip_gap_px": round(float(gap), 2),
                    "attachment": state,
                    "exposed_ends": len(errors),
                    "matched_angles": len(angles),
                }
                if errors:
                    g, d, end, _ = max(errors)
                    record.update(
                        mean_gap_px=round(float(np.mean([e[0] for e in errors])), 2),
                        worst_gap_px=round(float(g), 2),
                        direction=d,
                        end=end,
                    )
                if angles:
                    a, d = max(angles)
                    record.update(
                        mean_angle_deg=round(float(np.mean([v[0] for v in angles])), 2),
                        worst_angle_deg=round(float(a), 2),
                        angle_direction=d,
                    )
                result.append(record)
    return bank, result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--models", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument(
        "--viewer", type=Path, default=ROOT / "output/cast/CastViewer/assets"
    )
    parser.add_argument(
        "--data", type=Path, default=ROOT / "datadirs/fullgame_gog_hackable/Data"
    )
    parser.add_argument("--jobs", type=int, default=2)
    parser.add_argument("banks", nargs="*")
    args = parser.parse_args()
    paths = [args.models / (b + ".glb") for b in args.banks] or sorted(
        args.models.glob("*.glb")
    )
    if not paths:
        parser.error("No GLBs")
    args.output.parent.mkdir(exist_ok=True, parents=True)
    if args.jobs < 1:
        parser.error("--jobs must be positive")
    if args.jobs > 1 and len(paths) > 1:
        with TemporaryDirectory() as tmp:
            workers = []
            for i in range(min(args.jobs, len(paths))):
                out = Path(tmp) / f"{i}.csv"
                workers.append(
                    (
                        out,
                        subprocess.Popen(
                            [
                                sys.executable,
                                __file__,
                                "--models",
                                args.models,
                                "--output",
                                out,
                                "--viewer",
                                args.viewer,
                                "--data",
                                args.data,
                                "--jobs",
                                "1",
                                *[p.stem for p in paths[i :: args.jobs]],
                            ]
                        ),
                    )
                )
            codes = [job.wait() for _, job in workers]
            if any(codes):
                raise RuntimeError(f"Audit workers failed: {codes}")
            with args.output.open("wb") as stream:
                for i, (path, _) in enumerate(workers):
                    with path.open("rb") as src:
                        if i:
                            src.readline()
                        stream.write(src.read())
        return
    with args.output.open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=FIELDS)
        writer.writeheader()
        for p in paths:
            bank, rows = audit((p, args.viewer, args.data))
            writer.writerows(rows)
            stream.flush()
            print(bank, len(rows), flush=True)


if __name__ == "__main__":
    main()
