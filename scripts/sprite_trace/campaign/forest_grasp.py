"""Pose the articulated forest hands without changing arm lengths or skin weights."""

import numpy as np
from scipy.spatial.transform import Rotation

import forest_fingers as fingers
from guard_restore_ik import apply, arm, exp, log, skew, transpose, unit


def project(basis, links, pole, target, tangent, weight):
    """Correct small spline drift using a damped position and direction solve.

    Each world rotation moves the contact by the cross product of its
    increment and its own link. Only the last rotation moves the grip axis.
    The target is relative to the clavicle. A loose hand may fade out of
    the constraint as the handle clears the fingertips.
    """
    active = np.flatnonzero(weight > 0)
    if not len(active):
        return basis
    seed = basis[active]
    pose = seed.copy()
    for _ in range(6):
        segments = apply(pose, links[active])
        direction = pose[:, 3] @ pole
        delta = np.column_stack(
            (target[active] - segments.sum(1), tangent[active] - direction)
        )
        if np.max(np.abs(delta)) < 3e-6:
            break
        jac = np.zeros((len(pose), 6, 12))
        jac[:, :3] = -skew(segments).transpose(0, 2, 1, 3).reshape(len(pose), 3, 12)
        jac[:, 3:, 9:] = -skew(direction)
        normal = jac @ transpose(jac) + 1e-6 * np.eye(6)
        change = transpose(jac) @ np.linalg.solve(normal, delta[..., None])
        pose = exp(change.reshape(-1, 4, 3)) @ pose
    result = basis.copy()
    amount = weight[active, None, None]
    result[active] = exp(log(pose @ transpose(seed)) * amount) @ seed
    return result


class Arm:
    """Bind the physical palm to the elbow, independent of the grip signal."""

    def __init__(self, actor, world, side, px):
        self.actor = actor
        self.side = side
        self.px = px
        nodes, anchors, rotations, _ = arm(actor, side, world, px)
        self.names = [actor.nodes[j].name for j in nodes]
        self.base = anchors[:, 0]
        self.shoulder = rotations[:, 0]
        self.links = np.empty((len(world), 4, 3))
        self.links[:, :3] = apply(transpose(rotations[:, :3]), np.diff(anchors, axis=1))
        bind = actor.transforms()[nodes[-1], :3, :3]
        self.frame = unit(bind.T) @ fingers.palm_frame(side)
        self.palm = np.asarray(fingers.FIT[side]["pole"])

    def fit(self, pose, target, tangent, offset, approach, weight):
        """Use centimetres in the local palm frame and pixels in world space."""
        marker = (self.palm + offset) @ self.frame.T
        self.links[:, 3] = (marker + approach @ self.frame.T) * (self.px / 100)
        fitted = project(
            pose,
            self.links,
            self.frame[:, 2],
            target - self.base,
            unit(tangent),
            weight,
        )
        return fitted, marker

    def pin(self, pose, target, offset, active):
        """Close a fingertip contact without changing the palm's orientation.

        For an arrow the fingers must clear both halves of the string. A
        free wrist adjustment would roll them back across the cord. Use
        only the shoulder, upper arm and forearm to correct spline drift.
        """
        marker = (self.palm + offset) @ self.frame.T
        result = pose.copy()
        chain = result[active, :3].copy()
        if not len(chain):
            return result, marker
        palm = apply(result[active, 3], marker[active]) * (self.px / 100)
        aim = (target - self.base)[active] - palm
        links = self.links[active, :3]
        for _ in range(8):
            segments = apply(chain, links)
            delta = aim - segments.sum(1)
            if np.max(np.abs(delta)) < 3e-6:
                result[active, :3] = chain
                return result, marker
            jac = -skew(segments).transpose(0, 2, 1, 3).reshape(len(chain), 3, 9)
            normal = jac @ transpose(jac) + 1e-5 * np.eye(3)
            change = transpose(jac) @ np.linalg.solve(normal, delta[..., None])
            chain = exp(change.reshape(-1, 3, 3)) @ chain
        raise ValueError(f"{self.side} arm cannot reach the measured contact")

    def write(self, tracks, pose, marker, signal, bends):
        """Encode the grip and its inverse so closing fingers cannot move the wrist."""
        side = self.side
        curl = side + "Curl1"
        turn = Rotation.from_rotvec(signal)
        tracks[curl, "rotation"] = turn.as_quat()
        pivot = self.actor.nodes[self.actor.names[curl]].translation
        tracks[curl, "translation"] = turn.apply(pivot)
        tracks[side + "Grasp", "translation"] = turn.apply(marker)
        key = self.names[0], "rotation"
        parent = Rotation.from_quat(tracks[key]).as_matrix() @ transpose(self.shoulder)
        tracks[key] = Rotation.from_matrix(parent @ pose[:, 0]).as_quat()
        local = transpose(pose[:, :-1]) @ pose[:, 1:]
        local[:, -1] = local[:, -1] @ transpose(turn.as_matrix())
        for name, matrices in zip(self.names[1:], local.swapaxes(0, 1), strict=True):
            tracks[name, "rotation"] = Rotation.from_matrix(matrices).as_quat()
        angles = np.zeros((len(pose), len(fingers.CHAINS), 3))
        angles[:, :6, 2] = bends[:, :6]
        angles[:, 6:] = bends[:, 6:].reshape(-1, 2, 3)
        coords = np.deg2rad(angles) @ fingers.bend_axes(self.actor, side).T
        for suffix, rot in zip(fingers.CHAINS, coords.swapaxes(0, 1), strict=True):
            tracks[side + "Curl" + suffix, "rotation"] = Rotation.from_rotvec(
                rot
            ).as_quat()
