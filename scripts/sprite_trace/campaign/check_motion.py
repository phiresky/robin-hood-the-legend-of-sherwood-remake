"""Exercise every shared action against the reference rig and verify the walk loop."""

import numpy as np

from common import B, walk
from library import baseclips, catalog


def main():
    actions = catalog["RobinHood"]["actions"]
    clips = baseclips()
    assert clips.keys() == actions.keys()
    for name, frames in clips.items():
        assert len(frames) == actions[name]["poses"], name
        for index, (rotation, position, _) in enumerate(frames):
            assert rotation.shape == B.shape and position.shape == (3,), (name, index)
            assert np.isfinite(position).all(), (name, index)
            np.testing.assert_allclose(
                np.linalg.det(rotation), 1, atol=1e-5, err_msg=f"{name} frame {index}"
            )
    for start, end in zip(walk(0), walk(1), strict=True):
        np.testing.assert_allclose(start, end, atol=1e-8)
    print(f"Checked {len(clips)} clips and {sum(map(len, clips.values()))} poses")


if __name__ == "__main__":
    main()
