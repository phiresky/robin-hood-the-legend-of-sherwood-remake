"""Fit low ankle tracks where the generic stand-up crosses the planted leg."""

from scipy.spatial.transform import Rotation

from motion_soldier import _legs
from repair_cast import tracks_for
from repair_mounted import _dimensions

# Forward ankle positions in sprite pixels, right then left. Keep the two
# contacts distinct when the boots overlap in the profile view.
_ROLL = ((22, 18), (15, 11), (7, 8), (1, 7), (0, 4))
_BOW = ((17, 15), (10, 10), (2, 10), (-1, 10), (-1, 4))
_SHIELD = ((17, 15), (10, 12), (5, 10), (6, 9), (3, 5))
_OFFICER = ((18, 14), (12, 12), (5, 11), (8, 3), (1, 1))
_RISES = {
    "Guard A": (1, _ROLL),
    "Guard B": (1, _ROLL),
    "MerryManB": (1, _ROLL),
    "MerryManBow": (2, _BOW),
    "MerryManStaff": (2, _BOW),
    "Officer": (2, _OFFICER),
    "Officier B": (2, _OFFICER),
    "Soldier A": (2, ((19, 15), (12, 15), (9, 14), (9, 5), (7, 0))),
    "Soldier B": (3, ((14, 6.5), (4.5, -3))),
    "Trainer": (2, _SHIELD),
    "WillScarlet": (2, ((16, 14), (11, 10), (5, 8), (3, 6))),
    "MerryManA": (2, _SHIELD),
    "Longchamp": (1, _ROLL),
    "Friar Tuck": (2, ((16, 12), (12, 13), (10, 11), (10, 6), (9, 1), (8, -4))),
}
_SWORD = {"Soldier B", "Guard A", "Guard B", "MerryManBow", "Officer", "Friar Tuck"}


def select(bank, actions):
    family = bank.rstrip("0123456789")
    wanted = set()
    if family in _RISES and family != "Friar Tuck":
        wanted.add("StandingUp")
    if family in _SWORD:
        wanted.add("StandingUpSword")
    if family == "MerryManBow":
        wanted.add("StandingUpBow")
    if family == "Friar Tuck":
        wanted.add("HittingTarget")
    if family == "MerryManC":
        wanted.add("Turning")
    return actions & wanted, repair, ("StandingUp",) if family == "Soldier B" else ()


def repair(bank, clip, actor, tracks, original):
    family = bank.rstrip("0123456789")
    if clip.extras["loop"]:
        return
    bind, _, px = _dimensions(actor, bank)
    n = len(clip.extras["frames"])
    if family == "Soldier B" and clip.name == "StandingUpSword":
        # The upright and sword recoveries have identical sprite images
        # through the overhead catch, then enter different ready stances.
        rise = tracks_for(
            actor, next(c for c in actor.a.animations if c.name == "StandingUp")
        )
        for key in tracks.keys() & rise.keys():
            tracks[key][:9] = rise[key][:9]
        _legs(actor, tracks, 9, bind, px, ((-6, 5, -4), (5, 5, 3)))
    if clip.name == "Turning":
        start, path = (
            0,
            ((-3, -2), (0, -4), (4, -6), (1, -5), (-2, -3), (-4, 0), (-6, 4), (-5, 1)),
        )
    elif clip.name == "HittingTarget":
        start, path = 0, ((9, -5),) * n
    else:
        start, path = _RISES[family]
    height = 4 if family == "Friar Tuck" else 5
    width = 7 if family in {"Friar Tuck", "Officer", "MerryManC"} else 5
    for i, (right, left) in enumerate(path, start):
        if family == "Soldier B":
            if i == 3:
                _legs(actor, tracks, i, bind, px, ((-6.5, 5, right), (6.5, 5, left)))
            elif i == 4:
                _legs(actor, tracks, i, bind, px, ((-5, 5, right), (6, 5, left)))
        else:
            _legs(
                actor,
                tracks,
                i,
                bind,
                px,
                ((-width, height, right), (width, height, left)),
            )
        if start and i == start and family != "Soldier B":
            # Ease into the deep knee bend while the heel still pivots.
            for side in ("Left", "Right"):
                for joint in ("UpLeg", "Leg", "Foot"):
                    values = tracks[side + joint, "rotation"]
                    a, b = Rotation.from_quat(
                        [original[side + joint, "rotation"][i], values[i]]
                    )
                    values[i] = (a * (a.inv() * b) ** 0.75).as_quat()
