"""Compare the early-cloth repair with its exact source and saved predecessor."""
import argparse
import hashlib
import importlib.util
import json
from pathlib import Path

import numpy as np
from PIL import Image
from scipy.ndimage import label

p = argparse.ArgumentParser()
p.add_argument("base", type=Path)
p.add_argument("output", type=Path)
a = p.parse_args()
a.output.mkdir(exist_ok=False)
spec = importlib.util.spec_from_file_location("native_pose", a.base / "native_pose_v62.py")
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
sources = json.loads((a.base / "source-frames.json").read_text())
early = json.loads((a.base / "early-source-components-v1/report.json").read_text())
report = {"status": "PRIVATE_DIAGNOSTIC_NOT_APPROVAL", "models": [], "source_comparison": []}
for key in ("piege01e", "piege01i"):
    paths = [a.base / f"motion-candidate-v{v}/transition/{key}.glb" for v in (64, 65)]
    models = [module.NativePose(path) for path in paths]
    changed = []
    # All native frame boundaries, including both transition endpoints.
    src = next(row for row in sources if row["family"] == key)
    frames = [row for row in src["frames"] if row["state"] == "transition"]
    tick = 0
    for f in frames:
        rows = [m.sample(tick)[0] for m in models]
        assert [r["name"] for r in rows[0]] == [r["name"] for r in rows[1]]
        for old, new in zip(*rows):
            assert np.array_equal(old["faces"], new["faces"])
            error = float(np.linalg.norm(old["vertices"] - new["vertices"], axis=1).max())
            if error > 1e-5:
                changed.append({"frame": f["frame"], "node": new["name"], "maximum_vertex_change": error})
                assert f["frame"] in (1, 2), (f["frame"], new["name"], error)
                assert new["name"] in ("Empty bag", "Occupied bag"), new["name"]
        tick += f["delay"] + 1
    report["models"].append({"family": key, "inputs": [{"path": str(path), "sha256": hashlib.sha256(path.read_bytes()).hexdigest()} for path in paths], "changed": changed, "all_other_native_poses_and_endpoints_preserved": True})
    for frame in (1, 2):
        f = next(row for row in frames if row["frame"] == frame)
        im = np.array(Image.open(f["source"]).convert("RGBA"))
        x, y, w, h = f["bbox"]
        bounds = next(row["provisional_bag_bounds"] for row in early if row["family"] == key and row["frame"] == frame)
        yy, xx = np.mgrid[:h, :w]
        mask = (im[:, :, 3] > 0) & (xx+x >= bounds[0]) & (xx+x < bounds[2]) & (yy+y >= bounds[1]) & (yy+y < bounds[3])
        components, _ = label(mask)
        sizes = np.bincount(components.ravel()); sizes[0] = 0
        body = components == sizes.argmax()
        counts = []
        for version, folder in ((64, "phase-ownership-v64-all"), (65, "phase-ownership-v65-focused")):
            z = np.load(a.base / folder / key / f"transition-{frame}.npz")
            owner = z["owner"]
            missing = (im[:, :, 3] > 0) & (owner < 0)
            counts.append({"version": version, "body_source_pixels": int(body.sum()), "body_missing": int((body & missing).sum()), "other_missing": int((~body & missing).sum()), "outside_alpha": int(((im[:, :, 3] == 0) & (owner >= 0)).sum())})
        report["source_comparison"].append({"family": key, "frame": frame, "domain": "Prior provisional body bounds and largest alpha-connected component, not a new ownership approval", "counts": counts})
report["limitations"] = ["Native source coverage is a CPU geometric diagnostic, not saved GPU appearance approval.", "Remaining cord and counterweight coverage gaps require repair.", "Fractional contact, self-intersection, material reprojection and saved review remain required."]
(a.output / "report.json").write_text(json.dumps(report, indent=2) + "\n")
print(json.dumps(report, indent=2))
