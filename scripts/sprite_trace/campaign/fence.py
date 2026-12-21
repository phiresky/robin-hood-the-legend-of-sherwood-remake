"""Robin's two-handed quarterstaff defence, sidesteps and long jump."""

from common import J, a, align, bind, fk, idle, norm, np, pi, rotate, unit
from stride import _plant, _torso


def _reach(R, root, side, goal):
    # Aim the elbow toward the outside and down. Grip targets are measured
    # from the pelvis, in character heights, from side and front silhouettes.
    i, j, k = [J[side + b] for b in ("Arm", "ForeArm", "Hand")]
    h = -1 if side == "Right" else 1
    shoulder = (fk(R, root)[i, :3, 3] - a.origin) / a.height - root
    u, v = bind[j] - bind[i], bind[k] - bind[j]
    A, L = norm(u), norm(v)
    axis = unit(goal - shoulder)
    d = np.clip(norm(goal - shoulder), 0.056, A + L - 0.0005)
    pole = np.array([h * 0.73, -1.0, -0.43])
    pole = unit(pole - axis * (axis @ pole))
    proj = (d * d + A * A - L * L) / (2 * d)
    elbow = axis * proj + pole * np.sqrt(max(0, A * A - proj * proj))
    R[i] = align(u, elbow)
    R[j] = R[k] = align(v, axis * d - elbow)
    return shoulder + axis * d


def pose(index, frame, count):
    i, f = index, frame
    R, root = idle()
    # Combat stance with right foot forward.
    y, lean, turn, nod = 0.507, 12, 25, 4
    rx, lx, rz, lz = -0.074, 0.081, 0.138, -0.148
    rlift = llift = rp = lp = 0.0
    grip = np.array([-0.092, 0.17, 0.304])
    tip = np.array([-0.58, 0.636, 0.536])
    separation = 0.294
    free = None
    length = 0.509

    if i in (56, 57):
        n = f if i == 56 else [6, 5, 7, 8, 0][f]
        # Draw from the diagonal sling, rotate through horizontal, regrip.
        if n != 6:
            u = [0, 0.08, 0.23, 0.47, 0.71, 0.88, 1, 0.28, 0.1][n]
            y, lean, turn = 0.552 - 0.045 * u, 4 + 8 * u, 25 * u
            rz, lz = 0.138 * u, -0.148 * u
            grip = np.array(
                [
                    [-0.20, -0.041, -0.06],
                    [-0.20, -0.016, -0.095],
                    [-0.165, -0.044, 0.08],
                    [-0.112, -0.013, 0.16],
                    [-0.13, -0.028, 0.24],
                    [-0.08, 0.085, 0.275],
                    grip,
                    [-0.195, 0.017, 0.103],
                    [-0.188, -0.03, 0.026],
                ][n]
            )
            tip = np.array(
                [
                    [-0.48, -0.87, -0.10],
                    [-0.43, -0.89, 0.01],
                    [-0.25, -0.68, 0.7],
                    [-0.12, -0.20, 0.95],
                    [-0.16, 0.81, 0.56],
                    [-0.15, 0.975, 0.20],
                    tip,
                    [-0.7, -0.71, -0.01],
                    [-0.52, -0.85, -0.13],
                ][n]
            )
            length = [0.21, 0.27, 0.39, 0.59, 0.56, 0.47, 0.46, 0.31, 0.25][n]
            free = np.array(
                [
                    [0.194, -0.052, 0.065],
                    [0.2, -0.057, 0.04],
                    [0.15, -0.035, 0.10],
                    [0.125, 0.049, 0.17],
                    [0.114, 0.166, 0.197],
                    [0.175, -0.033, 0.13],
                    [0, 0, 0],
                    [0.12, 0.354, 0.11],
                    [0.126, 0.336, 0.041],
                ][n]
            )
    elif i == 58:
        grip[1] += 0.005 * np.sin(2 * pi * f / count)
    elif i in (59, 90):
        t = (
            [0, 0.63, 1, 0.88, 1, 0.63, 0][f]
            if i == 59
            else [0, 0.48, 0.86, 1, 0.88, 0.51][f]
        )
        lean += (1 if i == 59 else 16) * t
        nod += (0 if i == 59 else 26) * t
        grip = grip * (1 - t) + np.array([-0.114, -0.01, 0.22]) * t
        tip = tip * (1 - t) + np.array([-0.2, 0.955, 0.236]) * t
        free = (
            np.array([0.093, -0.035, 0.16]) * (1 - t)
            + np.array([0.005, 0.224, 0.252]) * t
        )
        length += 0.02 * t
    elif i in (60, 61):
        k = f if i == 60 else 5 - f
        y -= [0, 0.023, 0.062, 0.105, 0.068, 0.025][k]
        lean += [0, 2, 6, 9, 6, 3][k]
        rz += [0, 0.059, 0.119, 0.172, 0.105, 0.045][k]
        lz -= [0, 0.057, 0.091, 0.114, 0.072, 0.028][k]
        rlift = [0, 0.016, 0.018, 0, 0, 0][k]
        llift = [0, 0, 0, 0.005, 0.051, 0.035][k]
        lp = [0, 0, 4, 18, 29, 14][k]
        grip[2] += [0, 0.024, 0.05, 0.083, 0.045, 0.02][k]
    elif i in (62, 63):
        k = f if i == 62 else 5 - f
        step = [0, 0.048, 0.121, 0.143, 0.073, 0.028][k]
        rx -= step
        lx += step * 0.82
        y -= 0.27 * step
        rlift = [0, 0.03, 0.021, 0, 0, 0][k]
        llift = [0, 0, 0, 0, 0.034, 0.028][k]
        root[0] += [0, 0.016, 0.023, 0, -0.026, -0.014][k]
    elif i in (64, 65, 66):
        k = f if i == 64 else (4 if i == 66 else f + 5)
        if k != 9:
            y = [0.415, 0.273, 0.51, 0.575, 0.62, 0.56, 0.405, 0.345, 0.419][k]
            lean = [21, 38, 21, 28, 34, 27, 27, 24, 17][k]
            turn = [14, 0, -13, -26, -35, -32, -14, 2, 16][k]
            rz = [0.13, 0.12, 0.199, 0.269, 0.216, 0.324, 0.279, 0.178, 0.14][k]
            lz = [-0.12, -0.11, -0.19, -0.255, -0.268, -0.24, -0.17, -0.135, -0.12][k]
            rlift = [0, 0, 0.13, 0.087, 0.164, 0.015, 0, 0, 0][k]
            llift = [0, 0, 0.015, 0.119, 0.184, 0.131, 0.054, 0, 0][k]
            rp = [0, 0, 16, 6, -5, -25, -14, 0, 0][k]
            lp = [0, 12, 33, 49, 61, 52, 29, 0, 0][k]
            grip = np.array(
                [
                    [-0.22, -0.015, 0.221],
                    [-0.207, -0.05, 0.047],
                    [-0.204, -0.045, -0.06],
                    [-0.23, 0.006, -0.171],
                    [-0.224, 0.035, -0.286],
                    [-0.203, -0.023, -0.134],
                    [-0.179, -0.014, 0.055],
                    [-0.139, 0.006, 0.22],
                    [-0.118, 0.062, 0.26],
                ][k]
            )
            tip = np.array(
                [
                    [-0.17, 0.73, 0.68],
                    [0.20, 0.25, -0.96],
                    [-0.15, 0.06, -0.98],
                    [-0.015, 0.36, -0.94],
                    [0.41, 0.72, -0.63],
                    [0.05, 0.16, -0.98],
                    [-0.33, -0.64, -0.71],
                    [-0.54, -0.74, -0.39],
                    [-0.81, 0.26, 0.54],
                ][k]
            )
            free = np.array(
                [
                    [0.19, 0.084, 0.093],
                    [0.159, -0.031, 0.252],
                    [0.107, 0.197, 0.311],
                    [0.08, 0.216, 0.388],
                    [0.04, 0.205, 0.41],
                    [0.061, 0.222, 0.367],
                    [0.122, 0.14, 0.322],
                    [0.16, 0.019, 0.212],
                    [0.165, -0.021, 0.18],
                ][k]
            )
            length = [0.56, 0.5, 0.49, 0.5, 0.55, 0.49, 0.53, 0.48, 0.42][k]
    elif i in (84, 85, 86, 87):
        t = (
            [0, 0.53, 1][f]
            if i == 84
            else [1, 0.51, 0][f]
            if i == 85
            else [1, 0.97, 0.9, 0.9, 0.9, 0.58, 0][f]
            if i == 87
            else 1.0
        )
        lean -= 33 * t
        turn -= 24 * t
        nod -= 7 * t
        y -= 0.014 * t
        grip = grip * (1 - t) + np.array([-0.19, 0.338, 0.138]) * t
        tip = tip * (1 - t) + np.array([-0.849, 0.517, 0.058]) * t
        separation -= 0.02 * t
        if i == 87:
            jump = [0, -0.068, 0.022, 0.104, 0.104, 0.049, 0][f]
            y += jump
            h = [0, 0, 0.083, 0.22, 0.22, 0.102, 0][f]
            lean += 156 * h
            nod += 81 * h
            grip[1] += h * 0.15
            grip[2] += h * 0.32
            rlift, llift = h * 1.41, h * 0.94
            rz += h * 0.22
            lz += h * 0.58
            lp = h * 90
    elif i in (88, 89):
        t = (
            [0, 0.3, 0.62, 0.85, 1, 0.85, 0.62, 0.3, 0][f]
            if i == 88
            else [0, 0.22, 0.4, 0.22][f]
        )
        if i == 89:
            lean -= 22 * t
            root[2] -= 0.16 * t
            y -= 0.086 * t
            grip[1] -= 0.063 * t
            tip[1] -= t * 0.83
        else:
            nod += t * 28
            lean += 7 * t
            grip = np.array([-0.08, 0.099 - 0.17 * t, 0.268 - 0.058 * t])
            tip = np.array([-0.72, 0.37 - 0.42 * t, 0.66])
    else:
        raise ValueError(i)
    root[1] = y
    R[a.hip] = rotate("y", turn * 0.62)
    _torso(R, lean, turn, nod=nod)
    _plant(R, root, {"Right": (rx, rz, rp, rlift, -4), "Left": (lx, lz, lp, llift, 34)})
    right = _reach(R, root, "Right", grip)
    tip = unit(tip)
    if free is None:
        left = _reach(R, root, "Left", right - tip * separation)
        tip = unit(right - left)
    else:
        _reach(R, root, "Left", free)
    return R, root, ("staff", tip, length)
