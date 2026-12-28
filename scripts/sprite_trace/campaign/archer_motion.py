"""Trace archer locomotion and connect the measured bow poses to adjacent clips."""

import argparse
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from scipy.optimize import least_squares
from scipy.spatial.transform import Rotation as R

from archer_contacts import ENTER, HOLDS, START, STOP, offset
from archer_draw import palm
from armfit import align
from batches import height
from carryfit import subset
from halberd import prop_scale
from precision_feet import place_boot, world
from reconstruct_bow import _axes, _put
from repair_cast import refit, tracks_for
from stock_playback import correct
from stock_swing import grip

# Each measured pose contains the grip position (native pixels), forward axis
# and limb axis from the sixteen silhouettes. Use constant scale throughout.
MEASUREMENTS = {
    "WaitingUpright": [
        [[1.72, 40.55, -9.6], [-0.18, -0.15, -0.97], [0.57, 0.79, -0.22]]
    ]
    * 6,
    "WalkingUpright": [
        [[-0.05, 38.732, -8.657], [-0.146, -0.096, -0.985], [0.577, 0.8, -0.164]],
        [[-0.111, 38.777, -8.882], [0.008, -0.143, -0.99], [0.615, 0.781, -0.108]],
        [[0.437, 39.083, -8.897], [-0.201, -0.054, -0.978], [0.562, 0.811, -0.16]],
        [[1.582, 40.453, -9.072], [-0.169, -0.014, -0.986], [0.566, 0.817, -0.109]],
        [[1.98, 40.811, -9.32], [-0.183, 0.011, -0.983], [0.564, 0.82, -0.096]],
        [[0.953, 38.487, -8.843], [-0.163, -0.101, -0.981], [0.554, 0.814, -0.176]],
        [[1.192, 38.679, -8.937], [-0.148, -0.101, -0.984], [0.563, 0.809, -0.168]],
        [[1.332, 38.786, -8.817], [-0.115, -0.135, -0.984], [0.56, 0.809, -0.177]],
        [[0.956, 38.365, -8.769], [-0.137, -0.153, -0.979], [0.557, 0.805, -0.204]],
        [[0.883, 38.243, -8.779], [-0.129, -0.162, -0.978], [0.555, 0.805, -0.207]],
        [[0.956, 38.539, -8.837], [-0.139, -0.163, -0.977], [0.554, 0.805, -0.213]],
        [[2.199, 40.514, -9.351], [-0.115, -0.096, -0.989], [0.56, 0.816, -0.144]],
        [[1.377, 39.185, -8.896], [-0.127, -0.135, -0.983], [0.557, 0.81, -0.183]],
        [[2.422, 40.733, -9.289], [-0.084, -0.119, -0.989], [0.566, 0.812, -0.146]],
        [[2.234, 40.328, -9.276], [-0.107, -0.103, -0.989], [0.56, 0.815, -0.146]],
        [[2.105, 39.865, -9.178], [-0.085, -0.125, -0.989], [0.561, 0.814, -0.151]],
        [[0.921, 38.37, -8.815], [-0.169, -0.119, -0.978], [0.554, 0.809, -0.194]],
        [[1.149, 38.84, -8.983], [-0.168, -0.081, -0.983], [0.562, 0.811, -0.162]],
        [[1.182, 39.234, -9.039], [-0.155, -0.077, -0.985], [0.567, 0.809, -0.153]],
        [[-0.194, 37.862, -8.586], [-0.225, -0.098, -0.969], [0.555, 0.805, -0.21]],
        [[0.061, 38.117, -8.686], [-0.205, -0.1, -0.974], [0.561, 0.803, -0.2]],
        [[-0.047, 38.481, -8.651], [-0.14, -0.117, -0.983], [0.582, 0.794, -0.177]],
    ],
    "WalkingAlerted": [
        [[7.398, 25.405, 1.677], [-0.024, -0.867, 0.497], [-0.392, 0.466, 0.793]],
        [[7.501, 24.786, 1.284], [-0.074, -0.855, 0.513], [-0.452, 0.487, 0.747]],
        [[6.474, 25.814, 3.041], [-0.106, -0.789, 0.605], [-0.483, 0.573, 0.662]],
        [[7.122, 24.826, 2.416], [-0.104, -0.781, 0.616], [-0.528, 0.568, 0.631]],
        [[5.874, 25.959, 4.039], [-0.165, -0.709, 0.685], [-0.568, 0.636, 0.522]],
        [[6.492, 24.983, 3.943], [-0.192, -0.704, 0.684], [-0.605, 0.634, 0.483]],
        [[6.425, 25.036, 3.688], [-0.131, -0.721, 0.68], [-0.565, 0.618, 0.546]],
        [[7.255, 24.446, 2.423], [-0.088, -0.785, 0.613], [-0.532, 0.557, 0.637]],
        [[7.097, 24.825, 2.209], [-0.077, -0.816, 0.572], [-0.489, 0.531, 0.692]],
        [[7.454, 24.516, 1.785], [-0.071, -0.824, 0.562], [-0.494, 0.518, 0.698]],
        [[7.616, 24.779, 1.378], [0.002, -0.841, 0.54], [-0.444, 0.483, 0.755]],
        [[7.264, 25.331, 1.494], [-0.041, -0.872, 0.488], [-0.389, 0.464, 0.796]],
        [[8.017, 25.053, 0.78], [0.039, -0.886, 0.462], [-0.369, 0.417, 0.831]],
        [[8.14, 25.289, 1.043], [0.075, -0.889, 0.453], [-0.341, 0.404, 0.849]],
        [[8.78, 24.854, 0.382], [0.117, -0.901, 0.417], [-0.315, 0.364, 0.876]],
        [[9.189, 24.669, 0.055], [0.139, -0.914, 0.381], [-0.284, 0.331, 0.9]],
        [[9.013, 24.373, -0.106], [0.142, -0.908, 0.395], [-0.305, 0.339, 0.89]],
        [[9.113, 23.816, -0.798], [0.139, -0.908, 0.396], [-0.321, 0.337, 0.885]],
        [[8.256, 24.672, 0.982], [0.08, -0.888, 0.454], [-0.343, 0.403, 0.849]],
        [[8.045, 24.759, 0.996], [0.035, -0.887, 0.461], [-0.357, 0.419, 0.835]],
        [[7.972, 24.815, 1.097], [0.023, -0.887, 0.46], [-0.357, 0.423, 0.833]],
        [[7.587, 25.108, 1.45], [-0.016, -0.878, 0.479], [-0.377, 0.449, 0.81]],
    ],
    "WaitingAlerted": [
        [[6.366, 23.625, 5.232], [0.106, -0.905, 0.412], [-0.497, 0.31, 0.81]],
        [[6.458, 23.825, 5.316], [0.144, -0.891, 0.43], [-0.499, 0.31, 0.809]],
        [[5.443, 24.44, 6.757], [0.083, -0.888, 0.452], [-0.505, 0.353, 0.787]],
        [[5.825, 24.218, 6.212], [0.091, -0.896, 0.435], [-0.502, 0.337, 0.797]],
        [[5.393, 24.497, 6.937], [0.092, -0.883, 0.461], [-0.506, 0.357, 0.785]],
        [[6.95, 23.5, 4.603], [0.165, -0.896, 0.411], [-0.496, 0.285, 0.82]],
    ],
    "RunningUpright": [
        [[9.982, 32.563, 10.237], [0.09, -0.599, 0.796], [-0.214, 0.769, 0.602]],
        [[10.079, 32.344, 10.03], [0.09, -0.606, 0.79], [-0.215, 0.763, 0.61]],
        [[9.684, 30.331, 9.93], [0.113, -0.641, 0.759], [-0.275, 0.714, 0.644]],
        [[9.113, 31.746, 11.095], [0.091, -0.599, 0.796], [-0.28, 0.751, 0.597]],
        [[8.495, 29.73, 11.204], [0.085, -0.622, 0.779], [-0.34, 0.717, 0.609]],
        [[8.359, 29.907, 11.338], [0.062, -0.619, 0.783], [-0.343, 0.723, 0.599]],
        [[7.631, 28.12, 11.495], [0.065, -0.642, 0.764], [-0.4, 0.685, 0.609]],
        [[7.654, 28.148, 11.53], [0.071, -0.638, 0.767], [-0.401, 0.685, 0.608]],
        [[6.218, 27.364, 11.811], [0.043, -0.647, 0.762], [-0.462, 0.663, 0.589]],
        [[6.286, 27.29, 11.711], [0.046, -0.652, 0.757], [-0.463, 0.658, 0.594]],
        [[7.551, 28.242, 11.54], [0.064, -0.642, 0.764], [-0.398, 0.686, 0.609]],
        [[7.531, 28.217, 11.51], [0.061, -0.645, 0.762], [-0.398, 0.685, 0.611]],
        [[8.575, 29.811, 11.098], [0.101, -0.625, 0.774], [-0.337, 0.71, 0.618]],
        [[8.486, 30.057, 11.261], [0.102, -0.613, 0.783], [-0.339, 0.719, 0.607]],
        [[9.481, 30.943, 10.404], [0.108, -0.619, 0.778], [-0.275, 0.733, 0.622]],
        [[9.463, 30.901, 10.418], [0.102, -0.621, 0.777], [-0.275, 0.733, 0.622]],
        [[10.017, 32.713, 10.285], [0.112, -0.596, 0.795], [-0.214, 0.767, 0.605]],
        [[10.096, 32.708, 10.26], [0.129, -0.593, 0.795], [-0.214, 0.766, 0.606]],
        [[10.878, 31.552, 7.942], [0.132, -0.616, 0.777], [-0.122, 0.767, 0.629]],
        [[10.792, 32.21, 8.546], [0.126, -0.596, 0.793], [-0.129, 0.783, 0.609]],
        [[11.543, 30.82, 6.221], [0.19, -0.613, 0.767], [-0.029, 0.777, 0.629]],
        [[11.543, 30.63, 6.229], [0.173, -0.615, 0.769], [-0.032, 0.777, 0.629]],
        [[12.146, 29.068, 3.374], [0.282, -0.635, 0.719], [0.069, 0.761, 0.645]],
        [[12.133, 29.019, 3.306], [0.281, -0.638, 0.717], [0.069, 0.759, 0.648]],
        [[11.952, 27.165, 0.733], [0.273, -0.663, 0.697], [0.166, 0.746, 0.645]],
        [[11.924, 27.153, 0.687], [0.273, -0.663, 0.697], [0.165, 0.746, 0.645]],
        [[11.992, 28.207, 2.554], [0.271, -0.658, 0.703], [0.076, 0.742, 0.666]],
        [[11.812, 27.437, 1.886], [0.229, -0.685, 0.692], [0.082, 0.722, 0.687]],
        [[11.562, 30.519, 6.166], [0.18, -0.612, 0.77], [-0.032, 0.779, 0.626]],
        [[11.538, 30.534, 6.182], [0.179, -0.611, 0.771], [-0.031, 0.78, 0.625]],
        [[10.861, 30.81, 7.529], [0.114, -0.633, 0.766], [-0.121, 0.756, 0.643]],
        [[10.775, 31.413, 8.115], [0.114, -0.614, 0.781], [-0.124, 0.771, 0.625]],
    ],
    "TransitionWaitingUprightRunningUpright": [
        [[0.715, 43.017, -3.351], [0.214, 0.478, -0.852], [0.044, 0.866, 0.498]],
        [[-1.029, 41.478, 18.029], [0.124, 0.448, 0.885], [0.832, -0.533, 0.153]],
        [[9.559, 29.554, 10.777], [0.365, -0.655, 0.661], [0.261, -0.61, -0.748]],
    ],
    "TransitionWalkingUprightRunningUpright": [
        [[-3.998, 46.23, 1.003], [0.635, 0.135, -0.76], [0.514, 0.661, 0.547]],
        [[-1.169, 41.549, 18.018], [0.116, 0.443, 0.889], [0.831, -0.533, 0.158]],
        [[9.779, 28.727, 9.581], [0.326, -0.703, 0.632], [0.244, -0.584, -0.774]],
    ],
    "TransitionRunningUprightWaitingUpright": [
        [[10.76, 28.774, 8.148], [0.298, -0.644, 0.705], [-0.183, 0.686, 0.704]],
        [[11.008, 25.082, 4.013], [0.413, -0.743, 0.527], [-0.182, 0.5, 0.847]],
        [[10.216, 23.386, 1.534], [0.435, -0.807, 0.398], [-0.22, 0.334, 0.917]],
        [[9.5, 23.024, 0.509], [0.468, -0.833, 0.296], [-0.243, 0.2, 0.949]],
        [[4.354, 31.79, 16.264], [0.086, -0.439, 0.895], [-0.664, 0.644, 0.38]],
        [[5.664, 26.714, 11.347], [0.164, -0.741, 0.651], [-0.598, 0.45, 0.663]],
        [[-1.007, 41.542, 18.038], [0.128, 0.456, 0.881], [-0.831, 0.534, -0.155]],
        [[-2.986, 44.421, -0.137], [0.783, -0.175, -0.597], [-0.524, -0.703, -0.482]],
        [[-0.519, 44.997, -4.113], [0.073, 0.037, -0.997], [-0.69, -0.72, -0.077]],
        [[1.524, 41.734, -8.942], [-0.16, 0.102, -0.982], [-0.574, -0.818, 0.009]],
        [[2.624, 41.994, -9.847], [-0.03, -0.248, -0.968], [-0.614, -0.76, 0.214]],
    ],
    "TransitionRunningUprightWalkingUpright": [
        [[8.153, 35.632, 16.312], [0.082, -0.15, 0.985], [-0.612, 0.773, 0.168]],
        [[4.003, 27.939, 12.973], [0.104, -0.714, 0.693], [-0.608, 0.505, 0.612]],
        [[-4.399, 44.663, 0.135], [0.751, -0.117, -0.65], [0.527, 0.699, 0.483]],
        [[-0.472, 45.033, -4.009], [0.066, 0.028, -0.997], [0.691, 0.72, 0.066]],
        [[1.984, 40.413, -6.809], [0.104, 0.435, -0.894], [0.626, 0.671, 0.399]],
        [[0.491, 39.707, -8.86], [-0.17, -0.113, -0.979], [0.581, 0.791, -0.192]],
    ],
    "TransitionEquipBow": [
        [[5.174, 26.647, 9.882], [0.133, -0.833, 0.538], [-0.52, 0.404, 0.753]],
        [[2.368, 32.133, 17.158], [-0.162, -0.466, 0.87], [-0.802, 0.575, 0.159]],
        [[0.491, 30.618, 16.61], [-0.2, -0.457, 0.867], [-0.811, 0.574, 0.115]],
        [[-1.841, 29.847, 18.115], [-0.226, -0.44, 0.869], [-0.829, 0.556, 0.066]],
        [[-4.186, 29.092, 19.201], [-0.208, -0.359, 0.91], [-0.858, 0.514, 0.007]],
    ],
    "ClimbingLadderUp": [
        [[-1.286, 36.353, -14.073], [-0.244, 0.282, -0.928], [0.54, 0.834, 0.111]],
        [[-0.875, 36.93, -13.817], [-0.218, 0.341, -0.915], [0.544, 0.82, 0.176]],
        [[-0.046, 38.376, -12.632], [-0.174, 0.388, -0.905], [0.549, 0.801, 0.238]],
        [[0.753, 39.663, -11.17], [-0.173, 0.448, -0.877], [0.557, 0.779, 0.287]],
        [[0.202, 38.577, -11.003], [-0.164, 0.401, -0.901], [0.554, 0.794, 0.253]],
        [[1.161, 40.068, -11.92], [-0.136, 0.406, -0.904], [0.557, 0.786, 0.269]],
        [[1.021, 39.614, -13.288], [-0.143, 0.363, -0.921], [0.558, 0.798, 0.228]],
        [[1.937, 41.027, -12.241], [-0.129, 0.436, -0.89], [0.566, 0.769, 0.295]],
        [[-0.437, 37.834, -12.342], [-0.169, 0.359, -0.918], [0.543, 0.811, 0.218]],
        [[0.283, 38.954, -11.39], [-0.178, 0.424, -0.888], [0.554, 0.789, 0.266]],
        [[-0.871, 37.218, -11.816], [-0.198, 0.351, -0.915], [0.542, 0.817, 0.196]],
        [[-0.32, 37.972, -12.513], [-0.195, 0.355, -0.914], [0.547, 0.813, 0.199]],
    ],
}
EQUIP = "TransitionEquipBow"
CLIMB = "ClimbingLadderUp"
TARGETS = {**HOLDS, EQUIP: (0,) * 5, CLIMB: (None,) * 12}


STRIDES = {
    "WalkingUpright": (None,) * 22,
    "WalkingAlerted": (0,) * 22,
    "WaitingAlerted": (0,) * 6,
    "WaitingUpright": (None,) * 6,
}


def step(bank, c, a, tr, orig, *, limit_entry=False):
    name = c.name
    n = len(c.extras["frames"])
    px = prop_scale(a, bank)
    poses = STRIDES[name] if name in STRIDES else TARGETS[name]
    rows = MEASUREMENTS[name]
    if len(rows) != n:
        raise ValueError(name)
    for k, row in enumerate(rows):
        p, z, y = np.array(row)
        # Keep the same physical end in front when swinging over the shoulder.
        if (name in (ENTER, START) and k >= 1) or (name == STOP and k >= 7):
            y = -y
        if name == START and k == 0:
            y = np.array([0.56, 0.56, 0.62])
            z = np.array([0.55, 0.25, -0.68])
        d = poses[k]
        rot = R.from_matrix(np.column_stack([np.cross(y, z), y, z]))
        if d is not None:
            off = rot.apply(offset(d))
            dest = p + off
            right = palm(a, tr, k, "Right") * px
            if name in (START, ENTER) and k == 0:
                dest = palm(a, tr, k, "Left") * px
            grip(
                a,
                tr,
                k,
                px,
                palms=np.array([right, dest]),
                weapon="Bow",
                wrist_extension=0.05,
            )
            p = palm(a, tr, k, "Left") * px - off
        tr["Bow", "rotation"][k] = rot.as_quat()
        tr["Bow", "translation"][k] = p / px
        tr["Bow", "scale"][k] = 1
    if name in (START, STOP) or (limit_entry and name == ENTER):
        # Limit the larger tip displacement without breaking palm contact.
        i, j, limit = (0, 1, 33.0) if name in (START, ENTER) else (7, 6, 37.0)
        q = R.from_quat(tr["Bow", "rotation"][i])
        off = offset(poses[i])
        ends = np.array([[0, sgn * 20.55, -7.35] for sgn in (-1, 1)])
        other = (
            R.from_quat(tr["Bow", "rotation"][j]).apply(ends)
            + tr["Bow", "translation"][j] * px
        )
        hand = palm(a, tr, i, "Left") * px

        def objective(d):
            r = R.from_rotvec(d) * q
            gap = np.linalg.norm(r.apply(ends - off) + hand - other, axis=1)
            return np.r_[d, np.maximum(gap - limit, 0)]

        opt = least_squares(objective, [0.0, 0.0, 0.0])
        rot = R.from_rotvec(opt.x) * q
        if not opt.success:
            raise ValueError(opt.message)
        tr["Bow", "rotation"][i] = rot.as_quat()
        tr["Bow", "translation"][i] = (hand - rot.apply(off)) / px
    # At rest the two string halves meet midway between the tips.
    for i in range(n):
        rot = R.from_quat(tr["Bow", "rotation"][i]).as_matrix()
        rest = tr["Bow", "translation"][i] - 0.129 * 1.78 * rot[:, 2]
        for node, sign in (("Upper string", 1), ("Lower string", -1)):
            tip = rest + sign * 0.356 * 1.78 * rot[:, 1]
            _put(tr, node, i, tip, _axes(rest - tip, rot[:, 0]), [1.75, 0.356, 1.75])


def ladder(src, dst, donor):
    # Reverse the ascent cycle and match seven top-rung poses exactly.
    a, _ = subset(donor, ("",))
    data = {c.name: tracks_for(a, c) for c in a.a.animations}
    idle = "WaitingUpright"
    alert = "WaitingAlerted"
    climb = "ClimbingLadderUp"
    down = "TransitionWaitingCrouchedClimbingLadderDown"
    entry = "TransitionWaitingUprightClimbingLadderUp"
    walk = "TransitionWalkingAlertedWaitingAlerted"
    names = {name for name in data if "Ladder" in name} | {idle, alert, walk}
    extra = {
        "TransitionWaitingUprightRunningUpright",
        "TransitionRaisingSword",
        "TransitionLoweringSword",
        "TransitionWaitingAlertedRunningAlerted",
        "TransitionRunningAlertedWaitingAlerted",
    }
    names |= extra

    def apply(bank, c, model, tr, orig):
        n = len(c.extras["frames"])

        def copy(i, name, j):
            for key in tr:
                tr[key][i] = data[name][key][j]

        px = prop_scale(model, bank)

        def rel(t, k, part):
            w = world(model, t, k)
            return (w[model.names[part], :3, 3] - w[model.names["Hips"], :3, 3]) * px

        def push(i, side, delta):
            w = world(model, tr, i)
            arm, hand, parent = [
                w[model.names[side + x]] for x in ("Arm", "Hand", "Shoulder")
            ]
            ray = hand[:3, 3] - arm[:3, 3]
            change = align(ray, ray + delta / px)
            tr[side + "Arm", "rotation"][i] = R.from_matrix(
                parent[:3, :3].T @ change @ arm[:3, :3]
            ).as_quat()

        # Ease hand travel across the edges that also use this idle.
        if c.name in extra:
            i = (
                n - 1
                if c.name
                in ("TransitionLoweringSword", "TransitionRunningAlertedWaitingAlerted")
                else 0
            )
            side = (
                "Left"
                if c.name == "TransitionWaitingUprightRunningUpright"
                else "Right"
            )
            other = alert if "Alerted" in c.name else idle
            delta = rel(data[other], 0, side + "Hand") - rel(tr, i, side + "Hand")
            if "Sword" in c.name:
                push(i, side, delta * 0.13)
                return
            correct(
                model,
                tr,
                i,
                px,
                model.transforms(),
                height(bank) / px,
                world(model, tr, i),
                side,
                delta * 0.2,
            )
            return
        for i in range(n):
            if c.name in (idle, alert, walk):
                copy(i, c.name, i)
                if c.name == walk and i == 1:
                    copy(i, alert, 0)
            elif n == 12:
                copy(i, climb, i if "Up" in c.name else 11 - i)
            elif n == 9:
                if i == 0:
                    copy(i, idle, 0)
                elif i == 8:
                    copy(i, climb, 11)
                else:
                    copy(i, down, i)
            elif n == 8:
                if i == 7:
                    copy(i, idle, 0)
                else:
                    copy(i, down, 7 - i)
            elif n == 2:
                if i == int("Down" in c.name):
                    copy(i, idle, 0)
                else:
                    copy(i, entry, 1)
            else:
                raise ValueError(c.name)
        if n == 2 and c.name != walk:
            i = int("Down" not in c.name)
            key = ("LeftUpLeg", "rotation")
            q = R.from_quat(tr[key][:2])
            tr[key][i] = (
                q[i] * R.from_rotvec((q[i].inv() * q[1 - i]).as_rotvec() * 0.08)
            ).as_quat()
            for side in ("Left", "Right"):
                delta = rel(data[climb], 0, side + "ToeBase") - rel(
                    tr, i, side + "ToeBase"
                )
                if np.linalg.norm(delta) > 10:
                    w = world(model, tr, i)
                    place_boot(
                        model,
                        tr,
                        i,
                        side,
                        w[model.names[side + "ToeBase"], :3, 3] * px + delta * 0.32,
                        px,
                    )
            push(
                i,
                "Right",
                (rel(data[climb], 0, "RightHand") - rel(tr, i, "RightHand")) * 0.21,
            )
            # The alerted first step takes only one tick.
            if c.name == entry + "Alerted":
                for key in tr:
                    if key[1] != "rotation":
                        continue
                    q = R.from_quat(tr[key][:2])
                    delta = (q[0].inv() * q[1]).as_rotvec()
                    if np.linalg.norm(delta) > np.deg2rad(88):
                        excursion = delta * (1 - np.deg2rad(88) / np.linalg.norm(delta))
                        tr[key][0] = (q[0] * R.from_rotvec(0.48 * excursion)).as_quat()
                        tr[key][1] = (q[1] * R.from_rotvec(-0.52 * excursion)).as_quat()
        if n == 2:
            for side in ("Left", "Right"):
                toe = side + "ToeBase"
                origpos = [
                    world(model, tr, k)[model.names[toe], :3, 3] * px for k in range(2)
                ]
                if (
                    min(x[1] for x in origpos) < 4
                    and abs(origpos[0][1] - origpos[1][1]) < 4
                ):
                    i = 0 if c.name == walk else int("Down" not in c.name)
                    place_boot(model, tr, i, side, origpos[1 - i], px)

    refit(src, dst, only=names, hook=apply, isolated=True)


def join(src, dst, donor):
    # Several recovery clips use the same last four equip poses.
    a, _ = subset(src, ("",))
    data = {c.name: tracks_for(a, c) for c in a.a.animations}
    climb = "ClimbingLadderUp"
    equip = "TransitionEquipBow"
    load = "TransitionLoadingBow"
    names = {
        name
        for name in data
        if name.startswith("ClimbingLadder")
        or "ClimbingLadderDown" in name
        and len(data[name]["Hips", "translation"]) == 10
    } | {equip, "TransitionUnequipBow", "ExtractingArrowBow", "StandingUpBow"}
    actor, _ = subset(donor, ("StandingUpBow", "ExtractingArrowBow"))
    stand, extract = "StandingUpBow", "ExtractingArrowBow"
    trial = {c.name: tracks_for(actor, c) for c in actor.a.animations}
    names |= {load, "TransitionUnloadBow"}

    def apply(bank, c, model, tr, orig):
        n = len(c.extras["frames"])

        def copy(i, name, j):
            for key in tr:
                if key in data[name]:
                    tr[key][i] = data[name][key][j]

        if c.name in (stand, extract):
            # Keep the previously fitted embedded arrow until the pull is complete.
            for key in tr:
                if key[0] != "ExtractionArrow":
                    tr[key][:n] = trial[c.name][key][:n]
        if n == 12:
            for i in range(n):
                copy(i, climb, i if "Up" in c.name else 11 - i)
        elif n == 9:
            copy(8, climb, 11)
        else:
            for k in range(
                (
                    0
                    if c.name in (equip, "TransitionUnequipBow")
                    else (4 if c.name in (load, "TransitionUnloadBow") else 1)
                ),
                5,
            ):
                i = (
                    4 - k
                    if c.name in ("TransitionUnequipBow", load)
                    else (k if c.name == "TransitionUnloadBow" else n - 5 + k)
                )
                copy(i, equip, k)
                if k:
                    for key in tr:
                        if (
                            key[0]
                            not in (
                                "Bow",
                                "Upper string",
                                "Lower string",
                                "Arrow",
                                "ExtractionArrow",
                            )
                            and key in trial[stand]
                        ):
                            tr[key][i] = trial[stand][key][k + 6]
                    px = prop_scale(model, bank)
                    palms = (
                        np.array(
                            [palm(model, tr, i, "Right"), tr["Bow", "translation"][i]]
                        )
                        * px
                    )
                    if k == 4:
                        key = ("RightForeArm", "rotation")
                        q = R.from_quat(tr[key][i])
                        delta = (q.inv() * R.from_quat(data[load][key][1])).as_rotvec()
                        tr[key][i] = (q * R.from_rotvec(0.39 * delta)).as_quat()
                    grip(
                        model,
                        tr,
                        i,
                        px,
                        palms=palms,
                        weapon="Bow",
                        wrist_extension=0.05,
                    )
                    if c.name in (load, "TransitionUnloadBow"):
                        tr["Arrow", "translation"][i] = palm(model, tr, i, "Right")
            if n == 5:
                i = 0 if c.name == equip else 4

                def pos(k):
                    return world(model, tr, k)[model.names["RightToeBase"], :3, 3] * px

                place_boot(
                    model,
                    tr,
                    i,
                    "Right",
                    0.75 * pos(i) + 0.25 * pos(1 if i == 0 else 3),
                    px,
                )

    refit(src, dst, only=names, hook=apply, isolated=True)


def run(src, dst, donor):
    if (
        src.stem != "Archer00"
        or donor.stem != src.stem
        or dst.resolve() in (src.resolve(), donor.resolve())
    ):
        raise ValueError("Expected two Archer00 inputs and a fresh destination")
    with TemporaryDirectory() as work:
        first = Path(work) / "ladder" / src.name
        second = Path(work) / "run" / src.name
        ladder(src, first, donor)
        refit(first, second, only=set(TARGETS), hook=step, isolated=True)
        join(second, dst, donor)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("src", type=Path)
    p.add_argument("dst", type=Path)
    p.add_argument("donor", nargs="?", type=Path, help="24-iteration pose fit")
    p.add_argument(
        "--strides", action="store_true", help="Only refine the idle and walk cycles"
    )
    args = p.parse_args()
    if args.strides:
        refit(args.src, args.dst, only=set(STRIDES), hook=step, isolated=True)
    elif args.donor:
        run(args.src, args.dst, args.donor)
    else:
        p.error("A 24-iteration pose donor is required unless using --strides")
