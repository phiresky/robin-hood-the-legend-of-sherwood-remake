"""Fit the caparisoned horse to measured hoof tracks in withers-height units."""

from io import BytesIO
from math import sin, tau

import numpy as np
from PIL import Image
from scipy.spatial.transform import Rotation

from skin import File

LIMBS = ("LeftFore", "RightFore", "LeftHind", "RightHind")


def rot(x=0, y=0, z=0):
    return Rotation.from_euler("xyz", (x, y, z)).as_matrix()


def aim(a, b):
    a = a / np.linalg.norm(a)
    b = b / np.linalg.norm(b)
    return Rotation.from_quat([*np.cross(a, b), 1 + a @ b]).as_matrix()


def smooth(x):
    u = np.clip(x, 0.0, 1.0)
    return u * u * (3 - 2 * u)


def leg_ik(a, b, c, origin, target, front):
    # Sagittal bend. The carpus flexes forward and the hock flexes behind.
    delta = target - origin
    length = np.linalg.norm(delta)
    axis = delta / length
    bend = np.array([0, 0, 1.0 if front else -1.0])
    bend -= axis * (axis @ bend)
    bend /= np.linalg.norm(bend)
    upper = np.linalg.norm(b - a)
    lower = np.linalg.norm(c - b)
    # Allow the shoulder to slide beneath the cloth at full extension.
    extension = max(0.0, length - (upper + lower) * 0.995)
    root = origin + extension * axis
    length -= extension
    along = (length**2 + upper**2 - lower**2) / (2 * length)
    flex = np.sqrt(max(0, upper**2 - along**2))
    joint = root + axis * along + bend * flex
    return (root, aim(b - a, joint - root)), (joint, aim(c - b, target - joint))


class Warhorse:
    def __init__(self, path):
        m = File(str(path))
        prim = m.a.meshes[0].primitives[0]
        self.faces = m.get(prim.indices).reshape(-1, 3)
        self.uv = m.get(prim.attributes.TEXCOORD_0)
        tex = m.a.materials[prim.material].pbrMetallicRoughness.baseColorTexture.index
        self.pic = Image.open(
            BytesIO(m.view(m.a.images[m.a.textures[tex].source].bufferView))
        ).convert("RGB")
        v = m.get(prim.attributes.POSITION) * [-1.0, 1.0, -1.0]
        v[:, 1] -= v[:, 1].min()
        self.vertices = v = v / [0.528, 0.558, 0.528]
        v[:, 2] -= 0.05
        x, y, z = v.T
        self.normals = m.get(prim.attributes.NORMAL) * [-0.528, 0.558, -0.528]
        self.joints = {
            "Barrel": np.array([0.0, 1.0, 0.0]),
            "Neck": np.array([0, 0.88, 0.36]),
            "Poll": np.array([0, 1.17, 0.65]),
            "Tail": np.array([0, 0.93, -0.62]),
            "TailTip": np.array([0, 0.65, -0.80]),
        }
        self.parents = {
            "Barrel": None,
            "Neck": "Barrel",
            "Poll": "Neck",
            "Tail": "Barrel",
            "TailTip": "Tail",
        }
        neck = smooth((z - 0.25) / 0.29) * smooth((y - 0.62) / 0.42)
        head = smooth((z - 0.53) / 0.22)
        tail = smooth((-z - 0.716 + 0.095 * smooth((y - 0.625) / 0.2)) / 0.02) * smooth(
            (1.03 - y) / 0.13
        )
        tip = smooth((0.8 - y) / 0.32)
        layers = [
            1 - neck - tail,
            neck * (1 - head),
            neck * head,
            tail * (1 - tip),
            tail * tip,
        ]
        self.soles = {}
        for i, key in enumerate(LIMBS):
            front = i < 2
            side = 1 if i % 2 == 0 else -1
            keep = (x * side > 0) & (
                (z > 0.10) if front else ((z < -0.20) & (z > -0.728))
            )

            def center(lo, hi, keep=keep, key=key):
                part = v[keep & (y >= lo) & (y < hi)]
                if not len(part):
                    raise ValueError(f"No {key} cross section at {lo}")
                return np.median(part, axis=0)

            sole = center(0, 0.045)
            sole[1] = y[keep].min()
            ankle = center(0.115, 0.155)
            knee = center(0.315, 0.39)
            origin = np.array([side * 0.115, 0.735, 0.305 if front else -0.39])
            shin = key + "Cannon"
            foot = key + "Pastern"
            hoof = key + "Hoof"
            self.joints.update({key: origin, shin: knee, foot: ankle, hoof: sole})
            self.parents.update({key: "Barrel", shin: key, foot: shin, hoof: foot})
            self.soles[key] = v[keep & (y < 0.075)]
            leg = (
                keep
                * smooth(((0.60 if front else 0.690) - y) / (0.12 if front else 0.10))
                * (1 - tail)
            )
            leg *= smooth((x * side) / 0.065) * smooth(
                ((z - 0.1) if front else (-z - 0.20)) / 0.09
            )
            first = smooth((0.425 - y) / 0.15)
            second = smooth((0.19 - y) / 0.105)
            third = smooth((0.102 - y) / 0.041)
            layers[0] -= leg
            layers.extend(
                [
                    leg * (1 - first),
                    leg * (first - second),
                    leg * (second - third),
                    leg * third,
                ]
            )
        w = np.maximum(0, np.array(layers).T)
        self.indices = np.argsort(-w, axis=1)[:, :4]
        self.weights = np.take_along_axis(w, self.indices, axis=1)
        self.weights /= self.weights.sum(1, keepdims=True)

    def pose(self, frame, action, t):
        pitch = frame["pitch"]
        run = "Running" in action or "Charging" in action
        phase = tau * t * (2 if run else 1)
        body = rot(-pitch)
        seat = np.array(frame["seat"])
        joints = self.joints
        result = {"Barrel": (seat, body)}
        for part, angle in [
            ("Neck", 0.48 if "Dead" in action else 0.043 * sin(phase)),
            ("Poll", 0.12 if "Dead" in action else -0.03 * sin(phase)),
            ("Tail", (0.67 if run else 0.06) + 0.095 * sin(phase)),
            ("TailTip", 0.13 * sin(phase - 0.5)),
        ]:
            parent = self.parents[part]
            p, r = result[parent]
            result[part] = (
                p + r @ (joints[part] - joints[parent]),
                r @ rot(angle, 0, 0.085 * sin(phase) if "Tail" in part else 0),
            )
        for i, key in enumerate(LIMBS):
            shin, foot, hoof = key + "Cannon", key + "Pastern", key + "Hoof"
            a, b, c, d = (joints[n] for n in (key, shin, foot, hoof))
            target = np.array(frame["hooves"][i], float)
            target[2] -= 0.075
            target[0] = 0.6 * target[0] + 0.4 * d[0]
            landing = smooth(target[1] / 0.11)
            flex = landing * (0.35 if i < 2 else 0.20)
            sole_rot = rot(flex)
            target[1] -= ((self.soles[key] - d) @ sole_rot[1]).min()
            ankle = target + sole_rot @ (c - d)
            origin = seat + body @ (a - joints["Barrel"])
            result[key], result[shin] = leg_ik(a, b, c, origin, ankle, i < 2)
            result[foot] = (ankle, sole_rot)
            result[hoof] = (target, sole_rot)
        return result
