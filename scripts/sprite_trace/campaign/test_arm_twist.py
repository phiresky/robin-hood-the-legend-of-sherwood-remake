"""Small synthetic arm rigs exercise invariants independently of campaign assets."""

import unittest
from types import SimpleNamespace

import numpy as np
from scipy.optimize import approx_fprime
from scipy.spatial.transform import Rotation

from arm_twist import (
    branch_cost,
    halfway,
    joints,
    lift,
    matrix,
    objective,
    quat,
    refine,
    roll,
    solve,
    unit,
    unsafe_peak,
    worsens,
)
from arm_twist_skin import ArmEdges


class ArmTwistTests(unittest.TestCase):
    def setUp(self):
        self.rng = np.random.default_rng(42)
        self.axes = unit(self.rng.normal(size=(2, 3)))
        self.source = (
            Rotation.random(12, random_state=self.rng).as_matrix().reshape(4, 3, 3, 3)
        )
        self.theta = self.rng.normal(size=(4, 2)) * 0.3
        self.rest = np.repeat(np.eye(3)[None], 3, axis=0)

    def test_continuous_projection(self):
        actual = quat(roll(self.source, self.axes, self.theta))
        for joint in range(3):
            branch = lift(self.source, self.axes, self.rest, joint)
            coeff = branch[1]
            c, s = np.cos(0.5 * self.theta), np.sin(0.5 * self.theta)
            x, y = np.stack([c, s], axis=-1).transpose(1, 0, 2)
            if joint == 0:
                y[:] = [1, 0]
            if joint == 2:
                x[:] = [1, 0]
            dot = np.einsum("ni,nij,nj->n", x, coeff, y)
            np.testing.assert_allclose(abs(dot), abs(actual[:, joint, 3]), atol=1.0e-10)

            def loss(x, branch=branch):
                return branch_cost(x.reshape(-1, 2), branch)[0]

            estimate = approx_fprime(self.theta.ravel(), loss, 1.0e-7)
            np.testing.assert_allclose(
                estimate, branch_cost(self.theta, branch)[1].ravel(), atol=1.0e-5
            )

    def test_peak_between_old_keys(self):
        source = np.repeat(self.rest[None], 2, axis=0)
        source[:, 0] = Rotation.from_rotvec([[2.6, 0, 0], [-2.6, 0, 0]]).as_matrix()
        sampled = np.concatenate([source, matrix(halfway(quat(source)))])
        self.assertTrue(unsafe_peak(source, sampled, self.rest))
        self.assertFalse(unsafe_peak(source, source, self.rest))

    def test_exact_closure(self):
        src = joints(quat(self.source), self.axes)
        dst = joints(quat(roll(self.source, self.axes, self.theta)), self.axes)
        for a, b in zip(src, dst, strict=True):
            np.testing.assert_allclose(a, b, atol=1.0e-12)

    def test_edges_match_skinning(self):
        points = self.rng.normal(size=(6, 3))
        toy = SimpleNamespace(
            names={"TestArm": 0, "TestForeArm": 1, "TestHand": 2},
            nodes=[
                SimpleNamespace(children=[1]),
                SimpleNamespace(children=[2]),
                SimpleNamespace(children=[]),
            ],
            faces=np.arange(6).reshape(2, 3),
            v=points,
            coords=np.column_stack([points, np.ones(6)]),
            ids=[0, 1, 2],
            j=np.tile([0, 1, 2], (6, 1)),
            w=self.rng.dirichlet(np.ones(3), size=6),
            inv=np.tile(np.eye(4), (3, 1, 1)),
        )
        surf = ArmEdges(toy, "Test")

        def world(rot):
            w = np.tile(np.eye(4), (len(rot), 3, 1, 1))
            w[:, :, :3, :3] = rot
            for i in [1, 2]:
                w[:, i, :3, 3] = self.axes[i - 1]
                w[:, i] = w[:, i - 1] @ w[:, i]
            return w

        basis = surf.basis(world(self.source), self.axes)
        a, b = self.theta.T
        coeff = np.column_stack(
            [np.ones(len(a)), np.sin(a), 1 - np.cos(a), np.sin(b), 1 - np.cos(b)]
        )
        expected = surf.edge_vectors(world(roll(self.source, self.axes, self.theta)))
        np.testing.assert_allclose(
            np.einsum("ij,ijke->ike", coeff, basis), expected, atol=1.0e-10
        )

    def test_gradient(self):
        edges = self.rng.normal(size=(4, 5, 3, 11))
        for loop in [True, False]:
            args = (
                self.source,
                self.axes,
                self.rest,
                np.arange(1, 5 if loop else 4),
                loop,
                edges,
            )
            x = self.theta.ravel()
            estimate = approx_fprime(
                x, lambda t, args=args: objective(t, *args)[0], 1.0e-7
            )
            np.testing.assert_allclose(objective(x, *args)[1], estimate, atol=1.0e-4)

    def test_twist_relief_and_loop(self):
        src = np.repeat(self.rest[None], 4, axis=0)
        src[:, 1] = Rotation.from_rotvec(self.axes[0] * 2.95).as_matrix()
        edges = np.zeros((3, 5, 3, 1))
        edges[:, 0, 0] = 1
        theta = solve(
            src, self.axes, self.rest, np.arange(4) * 0.1, True, edges, upper_only=True
        )
        self.assertIsNotNone(theta)
        np.testing.assert_allclose(theta[:, 1], 0)
        np.testing.assert_allclose(theta[0], theta[-1])
        new = roll(src, self.axes, theta)
        self.assertLess(Rotation.from_matrix(new[:, 1]).magnitude().max(), 2.4)
        self.assertTrue(worsens(new, src, self.rest))

    def test_interpolation_and_step_control(self):
        keys = tuple((name, "rotation") for name in ("Arm", "ForeArm", "Hand"))
        times = np.arange(4) * 0.1
        source = quat(self.source)
        source[1] *= -1
        control = ("Prop", "scale")
        tr = {k: source[:, i] for i, k in enumerate(keys)}
        tr[control] = np.arange(12).reshape(4, 3)
        inter = {k: "LINEAR" for k in keys}
        inter[control] = "STEP"
        new, fit = refine(times, tr, inter, {keys: (self.axes, self.theta)})
        self.assertGreater(len(new), len(times))
        ix = np.searchsorted(new, times)
        np.testing.assert_array_equal(new[ix], times)
        np.testing.assert_array_equal(
            fit[control], tr[control][np.searchsorted(times, new, side="right") - 1]
        )
        updated = np.stack([fit[k] for k in keys], axis=1)
        np.testing.assert_allclose(
            matrix(updated[ix]), roll(self.source, self.axes, self.theta), atol=1.0e-6
        )
        np.testing.assert_allclose(
            matrix(halfway(source)), matrix(halfway(quat(self.source))), atol=1.0e-12
        )
