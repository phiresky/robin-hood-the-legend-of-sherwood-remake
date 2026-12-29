"""Tuck the feather inside RobinTown's hood only while the cloak is worn."""

import numpy as np
from repair_cast import append_track


def tuck(actor, doc, data, px):
    # The unweighted tip joint inherits the head transform in all clips.
    head = actor.names["Head"]
    tip = actor.names["head_end"]
    slot = actor.ids.index(tip)
    if tip not in actor.nodes[head].children or np.any(
        (actor.j == slot) & (actor.w > 0)
    ):
        raise ValueError("Unexpected RobinTown head rig")
    bind = actor.transforms()
    local = (actor.skin(bind) - bind[head, :3, 3]) * px
    # The highest red feather barbs are well above the curved green brim.
    # Feather only the attachment to the hat and never move the face.
    x, y, _ = local.T
    amount = np.clip((y - 9.25) / 2.75, 0, 1) * np.clip((x - 0.1) / 2.3, 0, 1)
    ids = np.flatnonzero(amount > 0)
    if not len(ids) or not np.all(
        (actor.w[ids] * (actor.j[ids] == actor.ids.index(head))).sum(1) > 0.999
    ):
        raise ValueError("Unexpected hat topology")
    attributes = doc["meshes"][0]["primitives"][0]["attributes"]
    for name in ("JOINTS_0", "WEIGHTS_0"):
        acc = doc["accessors"][attributes[name]]
        view = doc["bufferViews"][acc["bufferView"]]
        original = actor.get(attributes[name])
        if (
            acc.get("byteOffset", 0)
            or view.get("byteStride")
            or original.nbytes != view["byteLength"]
        ):
            raise ValueError("Expected packed skin attributes")
        buf = np.frombuffer(
            data,
            dtype=original.dtype,
            count=original.size,
            offset=view.get("byteOffset", 0),
        ).reshape(original.shape)
        buf[ids] = 0
        if name == "JOINTS_0":
            buf[ids, 0] = slot
            buf[ids[amount[ids] < 1], 1] = actor.ids.index(head)
        else:
            buf[ids, 0] = amount[ids]
            buf[ids, 1] = 1 - amount[ids]
        del buf
    delta = np.linalg.solve(bind[head, :3, :3], np.array([-3.4, -3.6, 0]) / px)
    for clip in doc["animations"]:
        for ch in clip["channels"]:
            if ch["target"] != {"node": actor.names["Town hood"], "path": "scale"}:
                continue
            show = actor.get(clip["samplers"][ch["sampler"]]["output"]).any(1)
            if show.any():
                translation = (
                    np.array(actor.nodes[tip].translation) + show[:, None] * delta
                )
                append_track(
                    doc, data, clip, (tip, "translation"), translation.astype("<f4")
                )
            break
