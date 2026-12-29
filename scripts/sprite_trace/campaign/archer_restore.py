"""Adapt the restored Archer's fingers and opposing thumbs to the slim bow handle.

Run on the shared, restored Archer.glb after restore_body.build. Use the existing
first knuckle tracks to preserve the same grip timing as the projectile, string
and bow. The angled shot passes just above the support thumb during release.
"""

import argparse
from pathlib import Path

import numpy as np
from carryfit import subset
from guard_restore_hand import Layout, rig
from halberd import prop_scale
from repair_cast import append_track, save
from scipy.spatial.transform import Rotation

# Match the 67 degree base curl used by the nock and grip constraints.
BEND = np.deg2rad(67)
# Joint positions and falloff distances are measured on the restored surface,
# in sprite pixels. Fitted at half and full grip to limit skin stretch and
# keep the thumb and fingers off the centerline of the leather winding.
LAYOUTS = {
    ("Archer", "Left"): Layout(
        (
            (-1.18425, -3.29402, BEND),
            (-1.42894, -4.52314, 0.97449),
            (-1.88525, -6.24715, 0.82503),
            (-1.45, -3.22232, 0.87),
            (-0.50789, -5.04985, -1.0155),
        ),
        (3.37, 5.58, 6.33118, 2.9496, 3.42256),
        (2.61, 1.75, 1.34522, 1.26222, 1.50877),
        (0.32, -3.20, 0.95),
    ),
    ("Archer", "Right"): Layout(
        (
            (-1.14526, -3.45908, BEND),
            (-1.16080, -4.53028, 1.02712),
            (-1.85117, -6.38, 0.68109),
            (-1.37470, -3.27, 0.79845),
            (-0.23338, -5.05, -1.01885),
        ),
        (3.37, 5.58, 6.14317, 2.75951, 3.61587),
        (1.97319, 1.75, 1.17796, 1.61041, 1.637),
        (0.32, -3.20, 0.95),
    ),
}


def closure(keys, axis):
    """Recover fractional flexion with either quaternion sign."""
    vectors = Rotation.from_quat(keys).as_rotvec()
    amount = vectors @ axis / (axis @ axis)
    if (
        not np.allclose(vectors, amount[:, None] * axis, atol=1e-5)
        or amount.min() < -1e-5
        or amount.max() > 1.00001
    ):
        raise ValueError("Unexpected Archer finger animation")
    return amount.clip(0, 1)


def build(src, dst):
    if src.resolve() == dst.resolve():
        raise ValueError("Use a separate output")
    a, doc = subset(src, ())
    if (
        not {"Bow", "Upper string", "Lower string", "Arrow", "LeftGrasp", "RightGrasp"}
        <= a.names.keys()
    ):
        raise ValueError("Expected the Archer bow assembly and fitted hands")
    data = bytearray(a.data)
    rigs = rig(a, doc, data, "Archer", prop_scale(a, "Archer00"), layouts=LAYOUTS)
    for clip in doc["animations"]:
        inputs = {
            ch["target"]["node"]: clip["samplers"][ch["sampler"]]
            for ch in clip["channels"]
            if ch["target"]["path"] == "rotation"
        }
        for hand in rigs.values():
            base, axis = hand.bends[0]
            if base not in inputs:
                continue
            sampler = inputs[base]
            if not np.array_equal(
                a.get(sampler["input"]), a.get(clip["samplers"][0]["input"])
            ):
                raise ValueError("Finger track timestamps differ")
            amount = closure(a.get(sampler["output"]), axis)
            for node, vec in hand.bends[1:]:
                keys = Rotation.from_rotvec(amount[:, None] * vec).as_quat()
                append_track(doc, data, clip, (node, "rotation"), keys.astype("<f4"))
    save(dst, doc, data)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("src", type=Path)
    parser.add_argument("dst", type=Path)
    args = parser.parse_args()
    build(args.src, args.dst)
