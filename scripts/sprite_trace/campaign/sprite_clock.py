"""Match the campaign sprite clock to native and interpolated GLB tracks."""

import numpy as np


def game_keys(extras, times):
    """Select each native pose plus the final closing key by timestamp."""
    times = np.asarray(times).ravel()
    waits = np.array([r[0] for r in extras["frames"]], dtype=float)
    if not len(waits) or np.any(waits < 0) or not np.all(np.isfinite(waits)):
        raise ValueError("Invalid frame wait times")
    wanted = np.r_[0, np.cumsum(waits + 1)] / 25
    if len(times) < len(wanted) or not np.all(np.diff(times) > 0):
        raise ValueError("Missing or non-monotone sample times")
    # Match the first key within one tenth of a millisecond and reject
    # ambiguous matches. Time stamps are single precision in the export.
    ids = np.searchsorted(times, wanted - 1e-4)
    if (
        ids[0] != 0
        or ids[-1] != len(times) - 1
        or np.any(np.abs(times[ids] - wanted) > 1e-4)
        or np.any(np.searchsorted(times, wanted + 1e-4, side="right") != ids + 1)
    ):
        raise ValueError("The clip has no unique sample at each native frame")
    return ids
