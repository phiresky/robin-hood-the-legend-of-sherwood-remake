"""Preserve the dropped halberd on the final death pose."""

import numpy as np
from armfit import align
from repair_mounted import _dimensions
from scipy.spatial.transform import Rotation


def select(bank, actions):
    deaths = {"DyingUpright", "DyingSword"}
    return actions & deaths if bank.startswith("Guard A") else set(), repair, ()


def repair(bank, clip, actor, tracks, original):
    # The body hides the middle of the shaft in the final views. Keep
    # the full length and the positive tip direction from the impact.
    end = len(clip.extras["frames"]) - 1
    _, _, px = _dimensions(actor, bank)
    scale = tracks["Pole", "scale"]
    rotation = tracks["Pole", "rotation"]
    scale[end] = scale[end - 1]
    prior = Rotation.from_quat(rotation[end - 1])
    shaft = prior.apply([0, 1, 0])
    # Minimize shaft-to-mask distance across the sixteen final views.
    # Keep the shaft radius above the floor when it settles.
    flat = np.array([np.sin(0.212), 0.0, np.cos(0.212)])
    rotation[end] = (Rotation.from_matrix(align(shaft, flat)) * prior).as_quat()
    tracks["Pole", "translation"][end] = np.array([5.18, 0.4, 1.30]) / px
