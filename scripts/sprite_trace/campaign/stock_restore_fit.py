"""Fit a two-handed crossbow grip to native masks with fixed arm lengths.

The stock is a single rigid transform. A pair of calibrated wrist frames on it
drives analytic elbow IK. Optimizing a complete clip at once keeps the muzzle
and both hands smooth. A differentiable skin evaluates clearance and strain.
The spatial renderer supplies silhouette gradients in twelve of sixteen views.
"""

import numpy as np
import torch
from scipy.optimize import minimize
from scipy.spatial.transform import Rotation
from sequence_fit import sample
from stock_hands import SIDES
from stock_restore_melee import BLOCK, FIGHT, REAR, SPIN
from stock_restore_rig import RELIEF, curled, palm, sleeve_weights, weapon


def tt(x):
    return torch.as_tensor(x, dtype=torch.float64)


def norm(x):
    return torch.linalg.vector_norm(x, dim=-1)


def normalize(x):
    return x / norm(x).clamp(min=1e-8).unsqueeze(-1)


def dot(a, b):
    return (a * b).sum(-1)


def rot(x):
    a = norm(x)
    return skewrot(
        x, torch.sinc(a / torch.pi), 0.5 * torch.sinc(a / (2 * torch.pi)) ** 2
    )


def skewrot(q, a, b):
    x, y, z = q.unbind(-1)
    o = torch.zeros_like(x)
    K = torch.stack([o, -z, y, z, o, -x, -y, x, o], dim=-1).reshape(*q.shape[:-1], 3, 3)
    return (
        torch.eye(3, dtype=q.dtype)
        + a[..., None, None] * K
        + b[..., None, None] * (K @ K)
    )


def aim(s, t):
    a = normalize(s)
    b = normalize(t)
    return skewrot(
        torch.linalg.cross(a, b), tt(1.0), (1 + dot(a, b)).clamp(min=1e-7).reciprocal()
    )


def applyr(R, v):
    return (R @ v[..., None])[..., 0]


def sq(x):
    return x.square().sum()


def pose_joint(a, px, side, sign, anchor):
    _, frame = palm(a, px, side, sign)
    # The right fingers sit below the trigger. The left supports the
    # forward stock without crossing the string, even while cocked.
    if sign < 0:
        angles = [-0.01, -0.40, 0.065]
        wrist = [-1.79 if anchor else -1.82, -2.46, -3.60]
    else:
        angles = [-0.01, 0.33, 0.01]
        wrist = [2.62 if anchor else 2.56, -2.20, 3.43]
    R = Rotation.from_rotvec(angles).as_matrix() @ np.diag([-sign, 1, -sign])
    return R @ frame.T, wrist


class HandSolve:
    def __init__(self, a, px, w, cases, backend, *, action, loop=False):
        self.a = a
        self.px = px
        self.w = w
        self.n = n = len(w)
        self.backend = backend
        self.fields = cases
        self.combat = action in FIGHT
        self.spin = action in SPIN
        self.overhead = action == "ExecutingSword"
        self.guard = action in BLOCK
        self.rear = action in REAR
        self.lean = action.endswith("BowLeaningOut")
        self.running_turn = action == "TransitionRunningAlertedWalkingAlerted"
        self.look_left = action == "LookingLeft"
        self.loading = action == "TransitionLoadingBow"
        self.combat_stride = action in ("WalkingSword", "WalkingBackwardsSword")
        self.held = self.lean and len(w) == 1
        self.aiming = action.startswith(("Aiming", "Shooting")) or self.lean
        self.anchor = action in ("WaitingUpright", "ShootingWithBow")
        self.loop = loop
        bind = a.transforms()
        bench = w[:, a.names["Crossbow"]]
        sc = np.linalg.norm(bench[:, :3, 2], axis=1)
        if np.any(sc < 1e-6):
            raise ValueError(f"{action}: cannot fit hidden crossbow")
        self.sc = tt(sc)
        self.origin = tt(bench[:, :3, 3]) * px
        self.original_axes = tt(bench[:, :3, :3] / sc[:, None, None])
        self.axes = self.original_axes.clone()
        if self.spin:
            # The limb silhouette fixes the stock's roll only modulo 180°.
            # At the end of the left swing, keep the wrist on the low side
            # of the shaft instead of turning both hands upside down.
            self.axes[-1] = self.axes[-1] @ tt(
                Rotation.from_rotvec([0, 0, np.pi]).as_matrix()
            )
        self.base = tt(bind[:, :3, 3]) * px
        self.init = tt(w[:, :, :3, 3]) * px
        self.initial = tt(w[:, :, :3, :3]) @ tt(np.linalg.pinv(bind[:, :3, :3]))
        self.spine = [
            a.names[s]
            for s in (
                "Hips",
                "Spine02",
                "Spine01",
                "Spine",
                "neck",
                "Head",
                "head_end",
                "headfront",
            )
        ]
        self.arms = arms = [
            [a.names[s + j] for j in ("Shoulder", "Arm", "ForeArm", "Hand")]
            for s, _ in SIDES
        ]
        self.arm0 = self.init[:, arms]
        self.base0 = self.base[np.asarray(arms)]
        self.arm_dirs = torch.diff(self.base0, dim=1)
        self.lengths = norm(self.arm_dirs)
        offset = [pose_joint(a, px, s, sg, self.anchor) for s, sg in SIDES]
        self.hand_rot = tt(np.stack([t[0] for t in offset]))
        self.wrists = tt(np.stack([t[1] for t in offset]))[None].repeat(n, 1, 1)
        self.wrists[:, :, 1] += 0.68 * (1 - self.sc[:, None])
        self.wrists[:, :, 0] -= tt([-0.37, 0.64]) * (1 - self.sc[:, None])
        if self.rear or self.guard or self.spin:
            shift = 2.60 if self.rear else 1.85
            self.wrists[:, :, 2] -= 1.76 if self.spin else shift
            self.wrists[:, 0, 0] -= 0.035
            self.wrists[:, 0, 1] -= 0.085
        support = [10.0, -0.8, 3.8]
        if self.lean:
            support = [10.0, -2.0, 2.4] if self.held else [10.0, -3.4, 1.8]
        self.elbow = tt([[-6.6, 2.0, -7.9], support])
        head = np.array(self.initial[:, self.spine[5]].numpy())
        look = Rotation.from_matrix(head).as_euler("yxz", degrees=True)
        look[:, 0] = np.clip(0.67 * look[:, 0], -25.0, 25.0)
        if action.startswith("Looking"):
            direction = 1 if action.startswith("LookingLeft") else -1
            base = -17 if action.endswith("Alerted") else 0
            look[:, 0] = base + np.array([0, 0.65, 1, 0.65, 0]) * (
                direction * 70 - base
            )
        look[:, 1] = np.clip(0.60 * look[:, 1], -6.0, 15.0)
        look[:, 2] = np.clip(0.4 * look[:, 2], -6.0, 6.0)
        self.Rh = tt(Rotation.from_euler("yxz", look, degrees=True).as_matrix())
        self.Tn = tt(Rotation.from_euler("yxz", look * 0.8, degrees=True).as_matrix())
        if self.lean:
            gaze = np.rad2deg(np.arcsin(-self.axes[:, 1, 2].numpy())) + 8.0
            self.Rh = tt(
                Rotation.from_euler(
                    "yxz", [[-2, g, 13] for g in gaze], degrees=True
                ).as_matrix()
            )
            self.Tn = tt(
                Rotation.from_euler(
                    "yxz", [[-9, g * 0.8, 13] for g in gaze], degrees=True
                ).as_matrix()
            )
        elif self.aiming:
            self.Rh = tt(
                Rotation.from_euler("yxz", [[-2, 8, 13]] * n, degrees=True).as_matrix()
            )
            self.Tn = tt(
                Rotation.from_euler("yxz", [[-9, 9, 13]] * n, degrees=True).as_matrix()
            )
        self.offset = tt(
            [0.11] * 3
            + [0.085] * 3
            + [0.08] * 3
            + [0.15] * 6
            + [0.12] * 6
            + [0.066] * 3
            + [0.77] * 3
            + [0.42] * 2
            + [0.22] * 2
            + [0.3] * 2
        )
        self.seed = tt(np.zeros((n, len(self.offset))))
        if self.guard:
            self.seed[:, 26] = 2.5
        if self.combat_stride:
            self.seed[:, 24] = -1.65
            self.seed[:, 26] = 3.5
        if self.look_left:
            self.seed[:, 24:27] = (
                applyr(self.axes.mT, tt([0.85, 29.5, 11.6]) - self.origin)
                / self.offset[24:27]
            )
            self.seed[:, 22] = 3.2
        if self.loading:
            self.seed[1:11, 25] = 3.8
            self.wrists[:11, :, 2] -= tt([0.45, 1.30])
            self.wrists[:11, 0, 1] -= 0.11
        self.orig = bind
        self.roll_axis = normalize(self.arm_dirs[:, 2])
        self.roll_u = normalize(torch.linalg.cross(self.roll_axis, self.arm_dirs[:, 1]))
        self.roll_v = torch.linalg.cross(self.roll_axis, self.roll_u)
        self.setup()

    def forward(self, x):
        p = x * self.offset
        spine = rot(p[:, 0:3])
        neck = rot(p[:, 3:6]) @ self.Tn
        head = rot(p[:, 6:9]) @ self.Rh
        collar = rot(p[:, 9:15].view(-1, 2, 3)) @ spine[:, None]
        elbow = self.elbow + p[:, 15:21].view(-1, 2, 3) * 18.0
        R = self.axes @ rot(p[:, 21:24])
        o = self.origin + applyr(self.axes, p[:, 24:27])
        wrists = self.wrists.clone()
        wrists[:, :, 2] += p[:, 27:29]
        if self.loading or self.combat:
            # The two curled glove surfaces span 6.32 px along the bore.
            gap = wrists[:, 1, 2] - wrists[:, 0, 2]
            wrists[:, 1, 2] += torch.nn.functional.softplus(6.32 - gap, beta=8)
        target = applyr(R[:, None], wrists) + o[:, None]
        palms = R[:, None] @ self.hand_rot
        b = self.arm0
        root = self.init[:, self.spine[1] : self.spine[1] + 1]
        sh = root + applyr(spine[:, None], b[:, :, 0] - root)
        start = sh + applyr(collar, b[:, :, 1] - b[:, :, 0])
        delta = target - start
        d = norm(delta).clamp(min=1e-4)
        along = delta / d[..., None]
        lengths = self.lengths
        E = applyr(R[:, None], elbow) + o[:, None] - start
        u = normalize(E - dot(E, along)[..., None] * along)
        arc = (lengths[:, 1] ** 2 + d * d - lengths[:, 2] ** 2) / (2 * d)
        over = lengths[:, 1] ** 2 - arc**2
        height = torch.sqrt(over.clamp(min=0.05))
        tip = start + along * arc[..., None] + height[..., None] * u
        bend = torch.stack([sh, start, tip, target], 2)
        upper = (
            aim(b[:, :, 2] - b[:, :, 1], tip - start)
            @ self.initial[:, [arm[1] for arm in self.arms]]
        )
        upper = rot(normalize(tip - start) * p[:, 29:31, None]) @ upper
        arm = applyr(palms, self.arm_dirs[None, :, 2])
        forearm = (
            rot(normalize(target - tip) * p[:, 31:33, None])
            @ aim(arm, target - tip)
            @ palms
        )
        armrot = torch.stack(
            [
                collar @ self.initial[:, [arm[0] for arm in self.arms]],
                upper,
                forearm,
                palms,
            ],
            2,
        )
        pos = self.init.clone()
        rotation = self.initial.clone()
        pos[:, self.arms] = bend
        rotation[:, self.arms] = armrot
        s = self.spine
        pos[:, s[1:5]] = root + applyr(spine[:, None], self.init[:, s[1:5]] - root)
        rotation[:, s[1:4]] = spine[:, None] @ self.initial[:, s[1:4]]
        pos[:, s[5]] = pos[:, s[4]] + applyr(neck, self.base[s[5]] - self.base[s[4]])
        pos[:, s[6:]] = pos[:, s[5:6]] + applyr(
            head[:, None], self.base[s[6:]] - self.base[s[5]]
        )
        rotation[:, s[4]] = neck
        rotation[:, s[5:]] = head[:, None]
        note = {
            "over": over,
            "axis": normalize(arm),
            "sleeve": normalize(target - tip),
            "bend": bend,
            "armrot": armrot,
            "rArm": upper,
            "rFore": forearm,
            "rHand": palms,
        }
        return pos, rotation, R, o, note

    def export(self, x):
        y = self.forward(tt(x.reshape(self.n, -1)))
        positions, axes, R, o = [v.detach().numpy() for v in y[:4]]
        joints = self.spine[1:] + [i for arm in self.arms for i in arm]
        w = self.w.copy()
        w[:, joints, :3, :3] = axes[:, joints] @ self.orig[joints, :3, :3]
        w[:, :, :3, 3][:, joints] = positions[:, joints] / self.px
        Q = R @ self.original_axes.numpy().transpose(0, 2, 1)
        for k in (
            "Crossbow",
            "Crossbow bolt",
            "Left crossbow string",
            "Right crossbow string",
        ):
            i = self.a.names[k]
            w[:, i, :3, :3] = Q @ w[:, i, :3, :3]
            w[:, i, :3, 3] = (
                np.einsum(
                    "ijk,ik->ij", Q, w[:, i, :3, 3] - self.origin.numpy() / self.px
                )
                + o / self.px
            )
        return w

    def setup(self):
        a = self.a
        px = self.px
        bind = self.orig
        v = curled(a, px)
        names = np.array(a.ids)
        h = np.zeros((len(a.v), len(names), 4), "f")
        idx, cols = np.where(a.w > 0)
        wt = a.w[idx, cols]
        js = a.j[idx, cols]
        h[idx, js, :3] = ((v[idx] - bind[names[js], :3, 3]) * px * wt[:, None]).astype(
            "f"
        )
        h[idx, js, 3] = wt
        self.names = names
        self.arm_indices = np.asarray(self.arms).T[1:3]
        for side, _ in SIDES:
            j = a.ids.index(a.names[side + "ForeArm"])
            w = sleeve_weights(a, bind, side)
            h = np.concatenate([h, h[:, j : j + 1] * w[:, 1:, None]], axis=1)
            h[:, j] *= w[:, 0, None]
        h = h.reshape(len(v), -1)
        select = np.array(a.ids)[a.j[np.arange(len(v)), a.w.argmax(1)]]
        ed = np.unique(
            np.sort(
                np.vstack([a.faces[:, col] for col in ([0, 1], [1, 2], [2, 0])]), 1
            ),
            axis=0,
        )
        ed = ed[
            np.isin(
                select[ed], [i for arm in self.arms for i in arm[:-1]] + self.spine[1:5]
            ).any(1)
        ]
        dist = np.linalg.norm(v[ed[:, 0]] - v[ed[:, 1]], axis=1) * px
        vals = (h[ed[:, 0]] - h[ed[:, 1]]) / dist.clip(min=0.005)[:, None]
        high = vals.reshape(len(vals), -1, 4)[:, :, 3].std(1)
        use = dist > 0.035
        rng = np.random.default_rng(411)
        weights = np.where(use, 0.17 + np.minimum(high * 5.2, 0.83), 0)
        self.strain = tt(
            vals[rng.choice(len(vals), 3600, p=weights / weights.sum(), replace=False)]
        )

        hands = np.asarray(self.arms)[:, -1]
        armids = np.flatnonzero(~np.isin(select, hands))
        candidate = v[armids] * px
        _, ids = np.unique(
            (candidate / 0.41).round().astype(int), axis=0, return_index=True
        )
        self.hull = tt(h[armids[ids]])
        rng = np.random.default_rng(515)
        tri, fr = sample(v, a.faces, rng, 5500)
        self.points = tt(np.einsum("ijk,ij->ik", h[tri], fr))
        obj, _, _, faces = weapon(a, px, padding=0.03)
        obj *= px
        idx, bary = sample(obj, faces, rng, 580)
        self.prop = tt(np.einsum("ijk,ij->ik", obj[idx], bary))
        self.mass = np.r_[np.full(5500, 0.76), np.full(580, 0.54)].astype("f")

    def roll(self, upper, forearm):
        local = upper.mT @ forearm
        u, v = self.roll_u, self.roll_v
        tu, tv = applyr(local, u), applyr(local, v)
        return torch.atan2(dot(tu, v) - dot(tv, u), dot(tu, u) + dot(tv, v))

    def stack(self, pos, rotations):
        # Remove most of the wrist roll near the elbow, then introduce it
        # along the radius. Use the same distribution as the exported skin.
        upper, forearm = self.arm_indices
        elbow = rotations[:, forearm]
        angle = self.roll(rotations[:, upper], elbow)
        relief = -angle[:, :, None] * tt(RELIEF)
        helpers = elbow[:, :, None] @ rot(
            relief[:, :, :, None] * self.roll_axis[None, :, None, :]
        )
        extra = pos[:, forearm, None, :, None].expand(-1, -1, len(RELIEF), -1, -1)
        joints = torch.cat((rotations[:, self.names], pos[:, self.names, :, None]), -1)
        helpers = torch.cat((helpers, extra), -1).flatten(1, 2)
        return torch.cat((joints, helpers), 1).transpose(-1, -2).reshape(self.n, -1, 3)

    def collision(self, pos, rotations, R, o, state, stage):
        sc = self.sc
        wrist = state["bend"]
        rel = (wrist - o[:, None, None]) @ R[:, None]
        v = torch.linspace(0, 1, 7, dtype=torch.float64).view(1, 1, -1, 1)
        sleeve = (1 - v) * rel[:, :, 2:3] + v * rel[:, :, 3:4]
        upper = (1 - v) * rel[:, :, 1:2] + v * rel[:, :, 2:3]
        envelope = torch.cat([upper, sleeve], 2)
        r = tt(
            [5.0, 5.1, 5.0, 4.7, 4.15, 3.8, 3.45, 3.0, 3.0, 2.8, 2.52, 2.32, 2.05, 1.76]
        )
        axis = (envelope[..., 2] + 8.2 * sc[:, None, None]).clamp(max=0)
        depth = torch.sqrt((envelope[..., :2] ** 2).sum(-1) + axis**2 + 1e-8)
        sleeve_cost = sq(
            (r[None, None, :] + 1.14 * sc[:, None, None] - depth).clamp(min=0)
        )
        torso = (pos[:, self.spine[:5]] - o[:, None]) @ R
        dz = (torso[..., 2] + 8.2 * sc[:, None]).clamp(max=0)
        d = torch.sqrt((torso[..., :2] ** 2).sum(-1) + dz**2 + 1e-8)
        chest = sq((tt([6.0, 7.65, 7.85, 7.80, 6.65]) - d).clamp(min=0))
        elbow = sq(
            (tt([4.0, 4.0])[None] - tt([-1.0, 1.0])[None] * rel[:, :, 2, 0]).clamp(
                min=0
            )
        )
        cost = (sleeve_cost + chest) * [23.0, 6.0, 2.0][stage] + elbow * 8
        if self.combat_stride:
            offset = torso[:, 1:4, 0]
            cost = cost + 32 * sq((9.50 - offset).clamp(min=0))
        if self.look_left:
            cost = cost + 32 * sq((8.3 - torso[:, 1:4, 0]).clamp(min=0))
        if self.loading:
            # Keep both knees behind the string while it travels past
            # the lower leg on the way from the stirrup to the trigger.
            knees = (
                pos[:, [self.a.names[s + "Leg"] for s, _ in SIDES]] - o[:, None]
            ) @ R
            cost = cost + 32 * sq((knees[3:9, :, 1] + 3.2).clamp(min=0))
            V = o[3:9]
            cost = (
                cost
                + 8 * sq(V - tt([1.5, 20.25, 12.6]))
                + 220 * sq(R[3:9, :, 2] - tt([0.0, -1.0, 0.04]))
            )
            cost = (
                cost
                + 14 * sq(o[-2] - tt([-6.5, 27.5, 12.1]))
                + 16 * sq(o[-1] - tt([-6.6, 32.0, 12.0]))
                + 15 * sq(rel[-2:, 0, 2] - tt([-4.9, -1.0, -12.0]))
            )
        if self.lean:
            # From the wall the left elbow can occupy the path of a drawn
            # string. Keep both sleeves below the entire draw corridor.
            span = envelope[..., 0].abs() / 15.23
            surface = (1.0 - span) * 1.53
            rear = -5.218 + span * 14.286
            below = (surface - envelope[..., 1]).clamp(min=0.0)
            behind = (rear - envelope[..., 2]).clamp(min=0.0)
            gap = torch.sqrt(below**2 + behind**2 + 1e-8)
            strength, margin = (1.2, 0.20) if self.held else (1.8, 0.35)
            cost = cost + strength * sq((r + margin - gap).clamp(min=0))
        T = self.stack(pos, rotations)
        length = norm(self.strain @ T)
        excess = (abs(length - 1.0) - 0.28).clamp(min=0.0)
        strength, barrier = (0.045, 0.20) if self.anchor else (0.065, 0.32)
        cost = cost + strength * sq(length - 1) + barrier * sq(excess)
        if stage:
            points = (self.hull @ T - o[:, None]) @ R / sc[:, None, None]
            back = 8.2
            # Smooth signed stock clearance, including the raised rail.
            off = points - tt([0.0, 0.30, (15.48 - back) * 0.5])
            inside = off.abs() - tt([0.91, 1.08, (15.48 + back) * 0.5])
            gap = inside.amax(-1)
            blocked = (0.38 - gap).clamp(min=0)
            if self.guard:
                cost = cost + 25 * sq((0.65 - gap).clamp(min=0))
            if self.loading:
                ready = points[9:]
                span = ready[..., 0].abs() / 15.23
                below = 1.53 * (1.0 - span) - ready[..., 1]
                behind = -5.218 + 14.286 * span - ready[..., 2]
                clear = torch.maximum(torch.maximum(below, -below - 0.6), behind)
                cost = cost + [0.0, 3.0, 70.0][stage] * sq((0.52 - clear).clamp(min=0))
            if self.lean:
                span = points[..., 0].abs() / 15.23
                below = 1.53 * (1.0 - span) - points[..., 1]
                behind = -5.218 + 14.286 * span - points[..., 2]
                # The single held pose needs less room above the string
                # than the moving stock and its release path.
                width, margin = (0.28, 0.52) if self.held else (1.10, 0.43)
                clear = torch.maximum(torch.maximum(below, -below - width), behind)
                cost = cost + [0.0, 3.0, 60.0][stage] * sq(
                    (margin - clear).clamp(min=0)
                )

            cost = cost + sq(blocked) * [0.0, 10.0, 140.0][stage]
        if stage:
            v = self.points @ T
            prop = (self.prop[None] * sc[:, None, None]) @ R.mT + o[:, None]
            allpoints = torch.cat([v, prop], 1)
            E, grad = self.backend(
                allpoints.detach().numpy().astype("f"), self.mass, self.fields
            )
            val = tt(E) + (tt(grad) * (allpoints - allpoints.detach())).sum()
            scale = [0.0, 0.1, 0.24] if self.anchor else [0.0, 0.075, 0.135]
            if self.look_left:
                scale = [0.0, 0.16, 0.40]
            if self.loading:
                scale = [0.0, 0.14, 0.35]
            if self.combat_stride:
                scale = [0.0, 0.14, 0.37]
            if self.running_turn:
                scale = [0.0, 0.18, 0.38]
            if self.combat:
                scale = [0.0, 0.21, 0.55]
            if self.lean:
                scale = [0.0, 0.2, 0.58] if self.held else [0.0, 0.14, 0.33]
            cost = cost + val * scale[stage]
        return cost

    def smooth(self, A, r, R, o, st, x):
        if self.n <= 1:
            return tt(0.0)
        # Match local arm movement, eye-line, grip motion and the stock endpoints.
        pelvis = A[:, self.spine[0]]
        hands = st["bend"][:, :, 1:] - pelvis[:, None, None]
        muzzle = o + R[:, :, 2] * 14.8
        axis = torch.cat([o - pelvis, muzzle - pelvis], dim=1)
        spine = r[:, self.spine[3:6]]
        arms = st["armrot"]
        local = arms[:, :, :-1].mT @ arms[:, :, 1:]

        def motion(y):
            d = (y.roll(-1, 0) - y) if self.loop else torch.diff(y, dim=0)
            a = (d.roll(-1, 0) - d) if self.loop else torch.diff(d, dim=0)
            return sq(d) + 2.0 * sq(a)

        return (
            0.36 * motion(hands)
            + 0.68 * motion(axis)
            + 7.5 * motion(spine)
            + 3.0 * motion(local)
            + 3.0 * motion(arms)
            + 0.7 * motion(x[:, 27:29])
        )

    def cost(self, x, stage):
        A, r, R, o, st = self.forward(x)
        dev = st["bend"] - self.arm0
        wrist = dot(st["axis"], st["sleeve"])
        reach = (2.0 - st["over"]).clamp(min=0)
        bend = (st["rFore"].mT @ st["rArm"]).diagonal(dim1=-1, dim2=-2).sum(-1)
        wristangle = (st["rFore"].mT @ st["rHand"]).diagonal(dim1=-1, dim2=-2).sum(-1)
        cost = (
            sq(x)
            + sq((2.21 - wristangle).clamp(min=0)) * 60.0
            + sq(dev[:, :, 1:3]) * 0.20
            + sq(dev[:, :, 3]) * 0.14
            + sq(1 - wrist) * 13.0
            + sq((0.70 - wrist).clamp(min=0)) * 280.0
            + sq((0.30 - bend).clamp(min=0)) * 17.0
            + sq(reach) * [0.5, 5.0, 35.0][stage]
        )
        if self.spin:
            cost = (
                cost
                + 11 * sq(o - self.origin)
                + 790 * sq(R[:, :, 2] - self.axes[:, :, 2])
                + 180 * sq(R[:, :, 0] - self.axes[:, :, 0])
            )
        if self.overhead:
            # Keep the loaded arm close to its normal pronation through
            # the lift. Crossing half a turn reverses the sleeve twist.
            angle = self.roll(st["rArm"], st["rFore"])
            cost = cost + 260 * (1 - torch.cos(angle[:, 0] - 2.08)).sum()
        if self.aiming:
            C = A[:, self.spine[5]] - o
            muzzle = R[:, :, 2]
            if self.anchor:
                # The rear elbow must stay below and behind the held trigger
                # as the bolt is released. Lifting it rotates the butt through
                # the leather sleeve and breaks the line of sight.
                rear = applyr(R.mT, st["bend"][:, 0, 2] - o)
                cost = (
                    cost
                    + 28 * sq(o - self.origin)
                    + 12 * sq(rear - tt([-4.8, -1.0, -12.45]))
                    + 25 * sq(dot(C, R[:, :, 0]) - 3.35)
                    + 8 * sq(x[:, 27] + 2.7)
                )
                cost = (
                    cost
                    + 2600 * sq(muzzle[:, :2])
                    + 24.0 * sq(dot(C, R[:, :, 1]) - 4.5)
                    + 3.0 * sq(dot(C, R[:, :, 0]) - 2.10)
                    + 6.0 * sq(dot(C, R[:, :, 2]) + 5.0)
                )
            elif self.lean:
                # Follow the pitched bore on the way down and back up.
                # A level sight line flattens the shot against lower targets.
                rear = applyr(R.mT, st["bend"][:, 0, 2] - o)
                cost = (
                    cost
                    + 14 * sq(o - self.origin)
                    + 5.0 * sq(rear - tt([-4.9, -1.0, -12.1]))
                    + 3300 * sq(muzzle - self.axes[:, :, 2])
                    + 11.0 * sq(dot(C, R[:, :, 1]) - 5.1)
                    + 5.0 * sq(dot(C, R[:, :, 0]) - 2.45)
                    + 4.0 * sq(dot(C, R[:, :, 2]) + 4.4)
                )
            else:
                cost = (
                    cost
                    + 2600 * sq(muzzle[:, :2])
                    + 9.0 * sq(dot(C, R[:, :, 1]) - 6.25)
                    + 3.0 * sq(dot(C, R[:, :, 0]) - 2.10)
                    + 3.0 * sq(dot(C, R[:, :, 2]) + 3.0)
                )
        elif self.anchor:
            # Measured location and bore angle of the standing crossbow.
            cost = (
                cost
                + 9.0 * sq(o - tt([-0.54, 29.3, 8.2]))
                + 120.0 * sq(R[:, :, 2] - tt([0.71, -0.12, 0.70]))
            )
        # A parry or strike can change direction within a single native
        # interval. Strong smoothing shortens the swing above the helmet.
        smooth = 0.35 if self.running_turn else 1.0
        if self.combat:
            smooth = 0.055 if self.guard or self.rear or self.spin else 0.10
        return (
            cost
            + smooth * self.smooth(A, r, R, o, st, x)
            + self.collision(A, r, R, o, st, stage)
        )

    def solve(self, iters=(80, 60, 55)):
        x = self.seed.detach().numpy().ravel()
        for stage, steps in enumerate(iters):
            if not steps:
                continue
            if stage and self.anchor:
                p, r, R, o, _ = self.forward(tt(x.reshape(self.n, -1)))
                near = (
                    (self.hull @ self.stack(p, r) - o[:, None])
                    @ R
                    / self.sc[:, None, None]
                )
                box = (near - tt([0.0, 0.30, 3.64])).abs() - tt([0.91, 1.08, 11.84])
                self.hull = self.hull[
                    (box.amax(-1) < (6.5 if stage == 1 else 3.5)).any(0)
                ]

            def objective(v, stage=stage):
                q = torch.tensor(v.reshape(self.n, -1), requires_grad=True)
                E = self.cost(q, stage)
                (g,) = torch.autograd.grad(E, q)
                return E.item(), g.numpy().ravel()

            result = minimize(
                objective,
                x,
                jac=True,
                method="L-BFGS-B",
                options={"maxiter": steps, "ftol": 1e-8, "maxcor": 20, "maxls": 50},
            )
            if result.status not in (0, 1) or not np.isfinite(result.fun):
                raise ValueError(f"Grip fit failed: {result.message}")
            x = result.x
        x = x.reshape(self.n, -1)
        state = self.forward(tt(x))[-1]
        if state["over"].min() <= 0.05:
            raise ValueError("A wrist lies beyond reach")
        return self.export(x)
