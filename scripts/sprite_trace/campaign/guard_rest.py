"""Restore the guards' resting hands and polearms before fitting their fingers."""

import numpy as np
from scipy.spatial.transform import Rotation

from armfit import align
from guard_bank import solve
from guard_parry import rotate_towards
from guard_turn import grip
from halberd import prop_scale
from precision_feet import place_boot, world
from repair_cast import refit, tracks_for
from repair_guards import observations
from repair_mounted import _dimensions, _hand


def collapse_grips(spear):
    if spear:
        return [(1, 12), (1, 11), (-2, 7), (-2, 7), (-2, 7), (0, 9), (4, 12), (5, 13)]
    # The halberd is dropped when the guard throws out his arms.
    return [(-9, 1), (-8, 2), (-14, -4), (-14, -4), (-14, -4)]


def fit_collapse(src, dest, gpu):
    """Follow the polearm down to the ground during the eight-frame collapse."""

    def step(bank, c, a, tr, orig):
        dims = _dimensions(a, bank)
        if len(c.extras["frames"]) != 8:
            raise ValueError(c.name)
        spear = bank == "Guard B00"
        solve(gpu, bank, c, a, tr, 25 if spear else 20)
        if spear:
            _hand(
                a,
                dims[0],
                world(a, tr, 5),
                dims[1],
                tr,
                5,
                "Right",
                np.array([-6, 13, 10]) / dims[2],
            )
        for k in range(5):
            grip(a, tr, k, dims, *collapse_grips(spear)[k])
        solve(gpu, bank, c, a, tr, 12)
        # Keep the shaft above the floor as the body settles.
        for k in (6, 7):
            tr["Pole", "translation"][k, 1] = (2.0 if spear else 1.4) / dims[2]

    refit(src, dest, only={"DyingSword", "DyingUpright"}, hook=step)


def fit_rest(src, dest, gpu):
    def prep(bank, c, a, tr, orig):
        dims = _dimensions(a, bank)
        if c.name == "BeingTied":
            donor = tracks_for(
                a,
                next(clip for clip in a.a.animations if clip.name == "StandingUpSword"),
            )
            center, d, _, _ = observations(bank, c.name)[0]
            rot = Rotation.from_quat(donor["Pole", "rotation"][0]).as_matrix()
            rot = align(rot[:, 1], d) @ rot
            for key, v in (
                ("scale", donor["Pole", "scale"][0]),
                ("translation", center / dims[2]),
                ("rotation", Rotation.from_matrix(rot).as_quat()),
            ):
                tr["Pole", key] = np.tile(v, (2, 1)).astype("f")
            positions = (5, 14) if bank == "Guard B00" else (14, 4)
            grip(a, tr, 0, dims, *positions)
            for _ in range(2):
                for side, sign in [("Right", -1), ("Left", 1)]:
                    place_boot(
                        a, tr, 0, side, [sign * 2.7, 8, 30], dims[2], [sign, 5, 1.8]
                    )
                solve(gpu, bank, c, a, tr, 17)
        else:
            donor = tracks_for(
                a,
                next(clip for clip in a.a.animations if clip.name == "SleepingUpright"),
            )
            if c.name != "SleepingUpright":
                index = len(c.extras["frames"]) - 1 if c.name == "Placeholder161" else 0
                for key in tr:
                    if key in donor:
                        tr[key][index] = donor[key][0]
            solve(gpu, bank, c, a, tr, 15)

    refit(
        src,
        dest,
        only={
            "BeingTied",
            "TransitionSleepingWaitingUpright",
            "Placeholder161",
            "SleepingUpright",
        },
        hook=prep,
    )


def settle_hands(src, dest, gpu):
    """Refit the landing after the halberd drops and the fingers uncurl."""

    def fit(bank, c, a, tr, orig):
        px = prop_scale(a, bank)
        dom = np.array([a.nodes[i].name for i in a.ids])[
            a.j[np.arange(len(a.j)), np.argmax(a.w, axis=1)]
        ]
        solve(gpu, bank, c, a, tr, 25)
        for key in orig:
            tr[key][:6] = orig[key][:6]
        for k in (6, 7):
            m = world(a, tr, k)
            v = a.skin(m) * px
            # The lowest boot vertices in the idle stance sit 3.1 to 3.3
            # pixels below the anchor. Limit root changes to preserve the
            # prone outline and correct deeper hand penetration at the arm.
            target = -3.1
            core = np.isin(dom, ["Hips", "LeftUpLeg", "RightUpLeg"])
            lift = min(0.15, max(0, target - v[core, 1].min()))
            p = next(
                i for i, node in enumerate(a.nodes) if a.names["Hips"] in node.children
            )
            tr["Hips", "translation"][k] += np.linalg.solve(
                m[p, :3, :3], [0, lift / px, 0]
            )
            tr["Pole", "translation"][k, 1] = 1.0 / px
            for side in ("Right", "Left"):
                mask = np.char.startswith(dom, side + "Curl") | (dom == side + "Hand")
                for _ in range(4):
                    m = world(a, tr, k)
                    hand = a.skin(m)[mask]
                    point = hand[hand[:, 1].argmin()]
                    step = target / px - point[1]
                    if step < 0.01 / px:
                        break
                    rotate_towards(
                        a,
                        tr,
                        k,
                        m,
                        side + "Arm",
                        side + "Shoulder",
                        point,
                        point + [0, step, 0],
                        1,
                    )

    refit(src, dest, only={"DyingUpright", "DyingSword"}, hook=fit)
