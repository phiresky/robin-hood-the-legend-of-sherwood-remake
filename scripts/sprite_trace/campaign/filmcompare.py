"""Compare native sprites with matching poses at half speed."""

import json

import numpy as np
from render import Model
from roster import source
from showfilm import Image, encode, gold, header, middle


def compare():
    for n, action, title in [
        ("RobinHood", "WalkingCrouched", "Robin Hood   /   Crouch walk"),
        ("WillScarlet", "StrikingRoundRightSword", "Will Scarlet   /   Round strike"),
        ("LittleJohn", "ParryingSword", "Little John   /   Parry"),
    ]:
        m = Model(n, 1024)
        root = source(n)
        profile = json.loads((root / "manifest.json").read_text())["profiles"][0]
        row = next(
            r for r in profile["rows"] if r["direction"] == 5 and r["action"] == action
        )
        base = header(
            title,
            "03    /    FRAME COMPARISON                                     HALF SPEED",
        )
        middle(base, 485, 1010, "ORIGINAL SPRITE    ×  8", 24, gold, 1)
        middle(base, 1425, 1010, "RECONSTRUCTED POSE", 24, gold, 1)
        cache = []
        for k, f in enumerate(row["frames"]):
            p = base.copy()
            arr = np.array(Image.open(root / row["path"] / f["file"]).convert("RGBA"))
            arr[(arr[:, :, :3] == [0, 251, 0]).all(2)] = 0
            arr[(arr[:, :, :3] == [0, 0, 255]).all(2)] = [4, 14, 12, 135]
            im = Image.fromarray(arr)
            im = im.resize((im.width * 8, im.height * 8), 0)
            p.paste(
                im,
                (
                    round(485 + 8 * (f["offset_x"] - profile["center_x"])),
                    round(814 + 8 * (f["offset_y"] - profile["center_y"])),
                ),
                im,
            )
            m.pose(action, k)
            args = 67.5, 33, 0.98 / m.H, 0.49
            im = m.show(*args)
            p.paste((11, 23, 23), (913, 63, 1937, 1087), m.show(*args, 1).getchannel(3))
            p.paste(im, (913, 63), im)
            cache.extend([p] * (f["delay"] + 1))
        for i in range(75):
            yield cache[(i // 2) % len(cache)]


if __name__ == "__main__":
    encode("comparison", compare())
