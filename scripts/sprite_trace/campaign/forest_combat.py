"""Plant Robin's boots and keep his palms on a moving two-handed staff.

Translations are in game pixels before export. Angles are in degrees from
the bind pose except for the shaft, whose rotation starts in combat guard.
"""

import numpy as np
from scipy.interpolate import CubicSpline
from scipy.spatial.transform import Rotation

import forest_relax as staff
import forest_transfer as transfer
from forest_flight import center_of_mass
from forest_grasp import Arm, project
from forest_pack import BOW, attach
from forest_stance import Leg, knee_direction
from guard_restore_ik import apply, arm, corrections, transpose
from john_combat import blend
from john_gait import JOINTS, SIDES, rotations
from leg_posture import orientation
from skin import skin_batch, skin_rows
from sprite_origin import NAME as ORIGIN
from stock_playback import world_matrices

MOVEMENT = np.array([0, 2, 5, 7, 10, 12, 14])
STEPS = 12


def checked(data, shape):
    values = np.asarray(data, dtype=float)
    if values.shape != shape or not np.isfinite(values).all():
        raise ValueError(f"Expected finite staff controls of shape {shape}")
    return values


def swing(data, ticks, staff, angles, movement=MOVEMENT):
    """Adjust the arc between native poses, preserving every measured key."""
    time, pole, left, right = zip(*data, strict=True)
    time = checked(time, (len(time),))
    if time[0] != 0 or time[-1] != movement[-1] or np.any(np.diff(time) <= 0):
        raise ValueError("The swing controls must span the moving interval")

    def offset(values, width):
        spline = CubicSpline(
            time, checked(values, (len(time), width)), bc_type="clamped"
        )
        # Solving both hands can leave sub-hundredth-degree corrections
        # at the native arm knots. The measured shaft stays fixed.
        tolerance = 1e-5 if width == 6 else 0.01
        if np.max(np.abs(spline(movement))) > tolerance:
            raise ValueError("The swing changes a measured pose")
        return spline(ticks)

    staff += offset(pole, 6)
    for side, offsets in zip(SIDES, (left, right), strict=True):
        delta = offset(offsets, 12)
        for j, part in enumerate(("Shoulder", "Arm", "ForeArm", "Hand")):
            angles[side + part] += delta[:, j * 3 : j * 3 + 3]


def channel(values, order, ticks, *size, movement=MOVEMENT):
    rows = checked(values, (max(order) + 1, *size))
    sample = blend(movement, rows[order], 0.116, ticks)
    # Evaluating the last cubic at its right edge can turn a flat heel
    # into a small negative angle outside the sole calibration.
    sample[ticks == movement[-1]] = rows[order[-1]]
    return sample


def curves(data, order, ticks, movement=MOVEMENT):
    def curve(values, *size):
        return channel(values, order, ticks, *size, movement=movement)

    angles = {name: curve(data["joints"][name], 3) for name in ("Hips", *JOINTS)}
    staff = curve(data["staff"], 6)
    if "swing" in data:
        swing(data["swing"], ticks, staff, angles, movement)
    return (
        curve(data["origin"], 3),
        curve(data["hips"], 3),
        staff,
        angles,
        curve(data["knees"], 2),
        None if "feet" in data else curve(data["heel"]),
    )


def repeat(first, count):
    return {
        key: np.tile(row[0], (count, 1)).astype(float) for key, row in first.items()
    }


def upper(actor, first, px, origin, hips, staff, angles):
    """The sprite anchor follows the body without moving the feet."""
    tr = repeat(first, len(hips))
    tr[ORIGIN, "translation"] = origin / px
    tr["Hips", "translation"] = hips * (100 / px)
    tr["Staff", "translation"] = (staff[:, :3] + origin) / px
    key = "Staff", "rotation"
    tr[key] = (
        Rotation.from_rotvec(staff[:, 3:], degrees=True)
        * Rotation.from_quat(first[key][0])
    ).as_quat()
    for name in ("Hips", *JOINTS):
        row = rotations(actor, name, angles[name])
        if name.endswith("Hand"):
            # The hand node encodes the grip. Cancel that signal at the
            # physical wrist so its angle stays independent of the fingers.
            turn = Rotation.from_quat(first[name[:-4] + "Curl1", "rotation"][0])
            row = (Rotation.from_quat(row) * turn.inv()).as_quat()
        tr[name, "rotation"] = row
    return tr


def sling(first, tr, px, data, ticks, movement=MOVEMENT, order=(0, 1, 2, 3, 3, 4, 0)):
    """Swing the rigid case about the midpoint of the two strap studs.

    The belt ends of the studs are already bound to the torso. Offset
    the other ends in spine space as the leading hip turns past the case.
    """
    pivot = checked(data["pivot"], (3,))
    motion = checked(data["motion"], (movement[-1] + 1, 6))
    poses = {0: np.zeros(6)}
    for time, pose in zip(movement, order, strict=True):
        if np.any(poses.setdefault(pose, motion[time]) != motion[time]):
            raise ValueError("The sling must match the guard and each repeated pose")
    values = CubicSpline(np.arange(len(motion)), motion, bc_type="clamped")(ticks)
    mount(first, tr, px, pivot, values)


def mount(first, tr, px, pivot, values):
    """Apply the sampled quiver swing in the spine frame about the belt studs."""
    turn = Rotation.from_rotvec(values[:, 3:], degrees=True)
    key = "Quiver mount", "translation"
    offset = first[key][0] * (px / 100) - pivot
    tr[key] = (turn.apply(offset) + pivot + values[:, :3]) * (100 / px)
    key = "Quiver mount", "rotation"
    tr[key] = (turn * Rotation.from_quat(first[key][0])).as_quat()


def lock(actor, guard, tr, px, station, *, sides=SIDES):
    """Recover the contact axis of each closed palm from the standing guard."""
    world = world_matrices(actor, tr)
    pole = actor.names["Staff"]
    center = world[:, pole, :3, 3] * px
    direction = orientation(world[:, pole])[:, :, 1]
    ref = orientation(guard[0, pole])[:, 1]
    for j, side in enumerate(SIDES):
        if side not in sides:
            continue
        _, joint, basis, _ = arm(actor, side, guard, px)
        links = apply(transpose(basis[:, :3]), np.diff(joint, axis=1))
        palm = tr[side + "Grasp", "translation"] * (px / 100)
        offset = np.empty((len(world), 4, 3))
        offset[:, :3] = links
        offset[:, 3] = palm
        axis = basis[0, -1].T @ ref
        nodes, xyz, active, _ = arm(actor, side, world, px)
        goal = center + station[:, j : j + 1] * direction - xyz[:, 0]
        fit = project(active, offset, axis, goal, direction, np.ones(len(world)))
        if np.max(np.abs(apply(fit, offset).sum(1) - goal)) > 1e-4:
            raise ValueError(f"{side} hand cannot reach the staff")
        for node, delta in corrections(nodes, active, fit):
            key = actor.nodes[node].name, "rotation"
            tr[key] = (
                Rotation.from_quat(tr[key]) * Rotation.from_rotvec(delta)
            ).as_quat()


def one_handed(actor, guard, tr, px, grip, *, curl):
    """Hold the shaft in the right hand and animate the free fingers."""
    lock(actor, guard, tr, px, grip, sides=("Right",))
    free_hand(actor, tr, px, "Left", curl)


def free_hand(actor, tr, px, side, curl):
    """Keep the supplied wrist orientation as the fingers open or close."""
    # Recover the physical wrist rotation before changing the grip signal.
    # Otherwise uncurling the fingers would twist the palm as well.
    world = world_matrices(actor, tr)
    chain = Arm(actor, world, side, px)
    _, _, basis, _ = arm(actor, side, world, px)
    turn = Rotation.from_quat(tr[side + "Curl1", "rotation"])
    basis[:, -1] = basis[:, -1] @ turn.as_matrix()
    pose = (
        Rotation.from_matrix(basis.reshape(-1, 3, 3)).as_quat().reshape(len(curl), 16)
    )
    staff.articulate(
        chain,
        tr,
        transfer.controls()[side],
        staff.controls()[side],
        pose,
        np.ones(len(curl)),
        curl,
    )


def palm_roll(world, names):
    """Match the staff's roll to the mean of the palms since the opening guard."""
    shaft = Rotation.from_matrix(orientation(world[:, names["Staff"]]))
    turns = []
    for side in SIDES:
        hand = Rotation.from_matrix(orientation(world[:, names[side + "Hand"]]))
        local = shaft.inv() * hand
        # The grip solve aligns each palm to the shaft's Y axis. Differences
        # in this frame must be pure twists about that same axis.
        q = (local * local[0].inv()).as_quat()
        if np.max(np.abs(q[:, [0, 2]])) > 1e-4:
            raise ValueError(f"{side} palm rotates away from the pole")
        turns.append(np.unwrap(2 * np.arctan2(q[:, 1], q[:, 3])))
    return np.mean(turns, axis=0)


def roll_with_hands(actor, tr):
    """Remove roll introduced by interpolating the weapon's aim from guard."""
    key = "Staff", "rotation"
    angle = palm_roll(world_matrices(actor, tr), actor.names)
    if np.abs(np.sin(angle[-1] / 2)) > 1e-5:
        raise ValueError("Palms disagree on the return to guard")
    correction = Rotation.from_euler("y", angle[:, None])
    tr[key] = (Rotation.from_quat(tr[key]) * correction).as_quat()


class Steps:
    """Hold each sole in world space as the sprite anchor moves."""

    def __init__(self, stance, paths):
        self.ankle, self.frame, self.toe, self.lift = {}, {}, {}, {}
        for side in SIDES:
            path = np.asarray(paths[side])
            pitch, yaw, lift = path[:, 3:].T
            ankle = path[:, :3].copy()
            turn = Rotation.from_euler("y", yaw[:, None], degrees=True).as_matrix()
            tilt = Rotation.from_euler("x", pitch[:, None], degrees=True).as_matrix()
            self.frame[side] = turn @ stance.foot[side] @ tilt
            self.ankle[side] = ankle
            self.lift[side] = lift
            # A raised heel bends the toes in the opposite direction. Keep
            # this rotation in foot space as the boot turns on the way down.
            foot = orientation(stance.bind[stance.actor.names[side + "Foot"]])
            key = side + "ToeBase", "rotation"
            toe = Rotation.from_quat(stance.first[key][0])
            bend = Rotation.from_euler(
                "x", -0.91 * np.clip(pitch[:, None], 0, 26), degrees=True
            )
            self.toe[key] = (
                Rotation.from_matrix(foot.T @ bend.as_matrix() @ foot) * toe
            ).as_quat()

    def place(self, stance, tr, world, knees, shift):
        tr.update(self.toe)
        for j, side in enumerate(SIDES):
            leg = Leg(stance.actor, stance.bind, world, stance.px, side)
            ankle = self.ankle[side].copy()
            ankle[:, 1] += shift[side]
            leg.place(tr, ankle, self.frame[side], knee_direction(knees[:, j]))


class Stance:
    """Hold the leading foot flat and roll the rear boot on its skinned sole."""

    def __init__(self, actor, first, px):
        if not 34.44 < px < 34.47 or any(
            (s + "Curl1", "rotation") not in first for s in SIDES
        ):
            raise ValueError("Use the articulated forest model with the staff guard")
        self.actor = actor
        self.first = first
        self.px = px
        self.bind = actor.transforms()
        self.guard = world_matrices(actor, repeat(first, 1))
        self.foot = {}
        self.ankle = {}
        self.sole = {}
        dominant = np.asarray(actor.ids)[
            actor.j[np.arange(len(actor.v)), np.argmax(actor.w, axis=1)]
        ]
        for side in SIDES:
            node = actor.names[side + "Foot"]
            self.foot[side] = (
                orientation(self.guard[0, node]) @ orientation(self.bind[node]).T
            )
            self.ankle[side] = self.guard[0, node, :3, 3] * px
            toe = actor.names[side + "ToeBase"]
            vertices = np.flatnonzero(np.isin(dominant, [node, toe]))
            self.sole[side] = skin_rows(actor, vertices)
        self.roll = self.calibrate()

    def tilt_boot(self, tr, world, ankle, pitch, pole, side):
        """Bend the toes opposite the heel to keep the forefoot in contact."""
        tilt = Rotation.from_euler("x", pitch[:, None], degrees=True).as_matrix()
        leg = Leg(self.actor, self.bind, world, self.px, side)
        leg.place(tr, ankle, self.foot[side] @ tilt, pole)
        foot = orientation(self.bind[self.actor.names[side + "Foot"]])
        key = side + "ToeBase", "rotation"
        toe = Rotation.from_quat(self.first[key][0])
        bend = Rotation.from_euler(
            "x", -0.91 * np.clip(pitch[:, None], 0, 26), degrees=True
        )
        tr[key] = (
            Rotation.from_matrix(foot.T @ bend.as_matrix() @ foot) * toe
        ).as_quat()

    def calibrate(self, side="Left"):
        """Integrate contact patch travel at half-degree heel intervals."""
        a = self.actor
        pitch = {"Left": np.arange(0, 47.5, 0.5), "Right": np.arange(0, -34.5, -0.5)}[
            side
        ]
        tr = repeat(self.first, len(pitch))
        ankle = np.tile(self.ankle[side], (len(pitch), 1))
        ids = [a.names[side + part] for part in ("UpLeg", "Leg", "Foot")]
        hip, knee, foot = self.guard[0, ids, :3, 3]
        pole = knee - foot - (hip - foot) * ((knee[1] - foot[1]) / (hip[1] - foot[1]))
        pole = np.tile(pole, (len(pitch), 1))
        rows = self.sole[side]
        world = world_matrices(a, tr)
        for _ in range(4):
            self.tilt_boot(tr, world, ankle, pitch, pole, side)
            world = world_matrices(a, tr)
            v = skin_batch(rows, world[:, a.ids] @ a.inv) * self.px
            height = v[:, :, 1].min(1)
            low = np.maximum(0, 1 - (v[:, :, 1] - height[:, None]) / 0.12) ** 2
            weight = low[:-1] + low[1:]
            drift = (
                np.sum(np.diff(v, axis=0) * weight[:, :, None], axis=1)
                / weight.sum(1)[:, None]
            )
            drift[:, 1] = 0
            ankle[1:] -= np.cumsum(drift, axis=0)
            ankle[:, 1] -= height
        if side == "Right":
            return CubicSpline(pitch[::-1], ankle[::-1], extrapolate=False)
        return CubicSpline(pitch, ankle, extrapolate=False)

    def plant(self, tr, world, knees, pitch, shift):
        if not np.all((0 <= pitch) & (pitch <= 47)):
            raise ValueError("Rear heel angle is outside the calibrated range")
        left = self.roll(pitch)
        right = np.tile(self.ankle["Right"], (len(pitch), 1))
        left[:, 1] += shift["Left"]
        right[:, 1] += shift["Right"]
        self.tilt_boot(tr, world, left, pitch, knee_direction(knees[:, 0]), "Left")
        leg = Leg(self.actor, self.bind, world, self.px, "Right")
        leg.place(tr, right, self.foot["Right"], knee_direction(knees[:, 1]))

    def balance(self, tr, knees, pitch, route, *, settle=False, steps=None):
        """Translate the loose roots together and replant after each correction."""
        shift = {side: np.zeros(len(route)) for side in SIDES}
        for _ in range(11):
            world = world_matrices(self.actor, tr)
            if steps is None:
                self.plant(tr, world, knees, pitch, shift)
            else:
                steps.place(self, tr, world, knees, shift)
            world = world_matrices(self.actor, tr)
            residual = route - center_of_mass(self.actor, world) * self.px
            gap = 0.0
            if settle or steps is not None:
                # The shin influences some heel vertices. Even at fixed ankle
                # height a deep block can move the sole through the floor.
                pose = world[:, self.actor.ids] @ self.actor.inv
                for side in SIDES:
                    vertices = skin_batch(self.sole[side], pose)
                    height = vertices[:, :, 1].min(1) * self.px
                    if steps is not None:
                        height -= steps.lift[side]
                    shift[side] -= height
                    gap = max(gap, np.max(np.abs(height)))
            if max(np.max(np.abs(residual)), gap) < 1e-6:
                return
            # The legs take part of each shift back as the feet replant.
            delta = residual * (1.155 / self.px)
            for name in ("Hips", ORIGIN, "Staff", *BOW):
                tr[name, "translation"] += delta * (100 if name == "Hips" else 1)
        raise ValueError("Cannot balance the staff action on its boot path")

    def motion(
        self,
        data,
        order,
        ticks,
        *,
        phase=None,
        settle=False,
        movement=MOVEMENT,
        hands=lock,
        steps=None,
    ):
        """Keep the bow on the torso and follow the specified foot contacts."""
        if phase is None:
            phase = ticks
        if ("feet" in data) != (steps is not None):
            raise ValueError("The staff action and its stepping controls disagree")
        actor, first, px = self.actor, self.first, self.px
        origin, hip, staff, angles, knees, pitch = curves(data, order, phase, movement)
        tr = upper(actor, first, px, origin, hip, staff, angles)
        if "mount" in data:
            sling(first, tr, px, data["mount"], ticks, movement, order)
        grip = channel(data["grip"], order, phase, 2, movement=movement)
        hands(actor, self.guard, tr, px, grip)
        # Ordinary blocks carry the bow with the torso. Deeper turns
        # can require a separate cord path between the measured poses.
        if len(data["bow"]) == max(order) + 1:
            bow = channel(data["bow"], order, phase, 9, movement=movement)
        else:
            samples = 4 * movement[-1] + 1
            bow = CubicSpline(
                np.arange(samples) / 4,
                checked(data["bow"], (samples, 9)),
                bc_type="clamped",
            )(ticks)
        spine = world_matrices(actor, tr)[:, actor.names["Spine"]]
        attach(tr, spine, px, first["Bow", "scale"][0], bow)
        # A takeoff or landing can occur between two integer ticks.
        times = np.asarray(data.get("mass_ticks", np.arange(movement[-1] + 1)))
        if (
            times.ndim != 1
            or len(times) < 2
            or times[0] != 0
            or times[-1] != movement[-1]
            or not np.all(np.diff(times) > 0)
        ):
            raise ValueError("Mass controls must span the staff action in order")
        # A transition can begin midway through a step or a crouch.
        start = checked(data.get("entry_velocity", [0, 0, 0]), (3,))
        route = CubicSpline(
            times,
            checked(data["mass"], (len(times), 3)),
            bc_type=((1, start), (1, np.zeros(3))),
        )(ticks)
        self.balance(tr, knees, pitch, route, settle=settle, steps=steps)
        return tr
