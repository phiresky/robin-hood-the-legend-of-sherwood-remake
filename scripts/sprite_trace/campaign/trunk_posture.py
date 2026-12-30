"""Redistribute excessive torso turns while retaining original limb paths."""

import argparse
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from scipy.spatial.transform import Rotation as R

from carryfit import subset
from cast_export import export, game_keys
from guard_restore_playback import insert, midpoint, write_tracks
from repair_cast import save

CHAIN = ("Hips", "Spine02", "Spine01", "Spine")


def solve(local):
    """Return local corrections expressed in aligned bind-frame axes."""
    cumulative = [R.identity(len(local[0]))]
    for part in local:
        cumulative.append(cumulative[-1] * part)
    rv = cumulative[-1].as_rotvec(degrees=True)
    total = np.linalg.norm(rv, axis=1)
    peak = np.max([np.degrees(q.magnitude()) for q in local], axis=0)
    # Share a deep bend between the three spine joints instead of folding
    # only at the waist. The soft limit leaves ordinary poses untouched.
    bend = np.clip((peak - 50) / 22, 0, 1)
    bend = bend * bend * (3 - 2 * bend)
    x = np.clip(total - 78, 0, None)
    excess = x - 15 * np.tanh(x / 15)
    angle = np.divide(excess, total, out=np.zeros_like(total), where=total > 0)
    amount = np.maximum(bend, np.clip(x / 12, 0, 1))
    # Turn the pelvis through 46% of the excess and unwind the chest by
    # the rest. The two inner links follow that arc at 40% and 75%.
    result = []
    for i, fraction in enumerate((0, 0.4, 0.75, 1)):
        target = R.from_rotvec(
            rv * (0.46 * angle + fraction * (1 - angle))[:, None], degrees=True
        )
        delta = cumulative[i].inv() * target
        if i in (1, 2):
            delta = R.from_rotvec(delta.as_rotvec() * amount[:, None])
        result.append(delta)
    return result, (peak > 50) | (total > 78)


def cumulative(tr):
    r = []
    for name in CHAIN:
        q = R.from_quat(tr[name, "rotation"])
        r.append(r[-1] * q if r else q)
    return r


def compensate(source, rotations, children):
    # A joint turned by D needs D^-1 applied to each child's local offset
    # and frame. This preserves even off-axis clavicle and thigh pivots.
    fitted = dict(rotations)
    original = cumulative(source)
    target = cumulative(rotations)
    for i, branch in enumerate(children):
        inv = target[i].inv() * original[i]
        for child in branch:
            key = child, "translation"
            fitted[key] = inv.apply(source[key])
            if child not in CHAIN:
                key = child, "rotation"
                fitted[key] = (inv * R.from_quat(source[key])).as_quat()
    return fitted


def refine(times, source, fit, children):
    # Trunk rotations interpolate independently. Compare the residual
    # offsets and limb-root orientations at interval midpoints.
    def mid(tr):
        return {
            key: midpoint(v, key[1] == "rotation", "LINEAR") for key, v in tr.items()
        }

    clock = times.copy()
    src = source.copy()
    for _ in range(10):
        s, t = mid(src), mid(fit)
        exact = compensate(s, t, children)
        needs = np.zeros(len(clock) - 1, dtype=bool)
        for key, v in exact.items():
            if key[1] == "translation":
                needs |= np.linalg.norm(t[key] - v, axis=1) > 0.022
            elif key[0] not in CHAIN:
                delta = R.from_quat(t[key]).inv() * R.from_quat(v)
                needs |= delta.magnitude() > 0.00085
        if not needs.any():
            break
        clock = insert(clock, (clock[:-1] + clock[1:]) * 0.5, needs)
        src = {k: insert(v, s[k], needs) for k, v in src.items()}
        fit = {k: insert(v, exact[k], needs) for k, v in fit.items()}
    return clock, fit


def update(m, doc, data, c, bind, children):
    refs = {
        (m.nodes[ch["target"]["node"]].name, ch["target"]["path"]): c["samplers"][
            ch["sampler"]
        ]
        for ch in c["channels"]
    }
    times = m.get(c["samplers"][0]["input"]).ravel()
    original = {k: m.get(s["output"]) for k, s in refs.items()}

    def track(name, kind):
        if (name, kind) in original:
            if refs[name, kind].get("interpolation", "LINEAR") != "LINEAR":
                raise ValueError(f"Unexpected interpolation of {name}.{kind}")
            return original[name, kind]
        default = getattr(m.nodes[m.names[name]], kind)
        if not default:
            default = [0.0, 0.0, 0.0, 1.0] if kind == "rotation" else [0.0, 0.0, 0.0]
        return np.broadcast_to(np.array(default, dtype="f"), (len(times), len(default)))

    q = [R.from_quat(track(n, "rotation")) for n in CHAIN]
    local = [bind[i - 1] * q[i] * bind[i].inv() for i in range(1, 4)]
    turns, active = solve(local)
    if not active.any():
        return 0, 0
    source = {("Hips", "rotation"): track("Hips", "rotation")}
    for branch in children:
        for node in branch:
            for kind in ("rotation", "translation"):
                source[node, kind] = track(node, kind)
    rotations = {}
    parent = R.identity()
    for i, name in enumerate(CHAIN):
        correction = bind[i].inv() * turns[i] * bind[i]
        r = parent.inv() * (q[i] * correction)
        rotations[name, "rotation"] = r.as_quat()
        parent = correction
    fit = compensate(source, rotations, children)
    for k, v in fit.items():
        v[~active] = source[k][~active]
    dense, fit = refine(times, source, fit, children)
    result = {k: v.astype("<f4") for k, v in fit.items()}
    for k, v in result.items():
        if k[1] == "rotation":
            flip = (v[:-1] * v[1:]).sum(1) < 0
            v[1:][np.cumsum(flip) % 2 == 1] *= -1
    if len(dense) > len(times):
        index = np.searchsorted(times, dense, side="right") - 1
        indices = np.searchsorted(dense, times)
        if not np.array_equal(dense[indices], times):
            raise ValueError("Lost original keys")
        u = np.zeros(len(index))
        ids = np.where(times[index] != dense)[0]
        j = index[ids]
        u[ids] = (dense[ids] - times[j]) / (times[j + 1] - times[j])
        for k, v in original.items():
            if k in result:
                continue
            val = v[index].copy()
            if refs[k].get("interpolation", "LINEAR") == "LINEAR":
                if k[1] == "rotation":
                    a = R.from_quat(v[j])
                    change = (a.inv() * R.from_quat(v[j + 1])).as_rotvec()
                    val[ids] = (a * R.from_rotvec(change * u[ids, None])).as_quat()
                else:
                    val[ids] += (v[j + 1] - v[j]) * u[ids, None]
            result[k] = val
    game_keys(c["extras"], dense)
    count = write_tracks(m, doc, data, c, times, source, dense, result)
    return int(active.sum()), count


def build(src, dst):
    if src.resolve() == dst.resolve() or (dst.exists() and dst.samefile(src)):
        raise ValueError("Use separate output")
    m, doc = subset(src, ())
    data = bytearray(m.data)
    changes = {}
    if all(n in m.names for n in CHAIN):
        rest = m.transforms()
        bind = [R.from_matrix(rest[m.names[n], :3, :3].copy()) for n in CHAIN]
        children = [
            [m.nodes[i].name for i in m.nodes[m.names[n]].children] for n in CHAIN
        ]
        for c in doc["animations"]:
            active, extra = update(m, doc, data, c, bind, children)
            if active:
                changes[c["name"]] = (active, extra)
    dst.parent.mkdir(exist_ok=True, parents=True)
    with TemporaryDirectory(dir=dst.parent) as tmp:
        staged = Path(tmp) / dst.name
        save(staged, doc, data)
        export(staged, dst)
    return changes


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("src", type=Path)
    parser.add_argument("dst", type=Path)
    print(build(**vars(parser.parse_args())))
