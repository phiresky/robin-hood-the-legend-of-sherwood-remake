"""Refine a frozen character atlas using independent multi-view pose samples.

Run from output/cast with single-thread BLAS. The command writes a model and a
JSON decision for each named bank. A rejection copies the unchanged input.

    python "$tools/refine_albedo.py" --prior ../inverse --root ../phase2/texture \
        Crossbowman00 RobinHood LittleJohn Knight03

The optional --models directory replaces the source GLBs while keeping the
prior roster, lighting and coverage settings. Supply banks in batches to
amortize the renderer and surface projector compilation costs.
"""

import argparse
import json
import shutil
import tempfile
from pathlib import Path

import numpy as np
from carryfit import subset
from fastbake import STYLES, Fast, height
from inverse_texture import _observe
from pixel_cast import read, transform
from pixel_texture import _training
from reconstruct_color import _recolor, _replace
from reconstruct_score import _reference, _rendered, measure, sample
from scipy import sparse


class _Renderer(Fast):
    """Use exactly the frozen projection, exposure and edge response."""

    def __init__(self, bank, actor, lighting, shadow):
        super().__init__(
            bank, height(bank), 1, style=STYLES[lighting["style"]], model=actor
        )
        if shadow is not None and len(shadow) not in (3, 9):
            raise ValueError("Surface correspondences require the fixed camera")
        self.shadow = shadow

    def render(self, matrix):
        return super().render(matrix, shadow=self.shadow)


def _split(actions):
    # A new sample probes whether corrections generalize beyond the poses
    # already used in fitting and choosing the previous release.
    old = set(sample(actions))
    old.update(
        (name, k) for name, keys in _training(actions, limit=36).items() for k in keys
    )
    fresh = [
        (name, k)
        for name, row in sorted(actions.items())
        if row["directions"] == 16 and name != "WaitingHidden"
        for k in range(row["poses"])
        if (name, k) not in old
    ]
    if len(fresh) < 56:
        return None
    rng = np.random.default_rng(20261227)
    rng.shuffle(fresh)
    held = fresh[:16]
    training = {}
    for name, k in fresh[16:56]:
        training.setdefault(name, []).append(k)
    return training, held


def _fit(actor, samples):
    """Fit bounded channel gains with a full barycentric data term."""
    face, bary, light, error, weight = [np.concatenate(col) for col in zip(*samples)]
    points, index = np.unique(actor.v.round(5), axis=0, return_inverse=True)
    index = index.ravel()
    tri = index[actor.faces]
    edges = sparse.csr_matrix(
        (np.ones(tri.size, "f"), (tri.ravel(), tri[:, [1, 2, 0]].ravel())),
        shape=(len(points), len(points)),
    )
    edges += edges.T
    tex = np.asarray(actor.pic.resize((512, 512)), dtype="f")
    x, y = (actor.uv * 512).astype("i").clip(0, 511).T
    tint = np.zeros((len(points), 3), "f")
    np.add.at(tint, index, tex[y, x, :3])
    tint /= np.bincount(index)[:, None]
    p, q = edges.nonzero()
    edges.data[:] = 0.9 / (1 + np.mean((tint[p] - tint[q]) ** 2, 1) / 36**2)
    degree = np.asarray(edges.sum(axis=1)).ravel()
    mesh = sparse.csr_matrix(
        (bary.ravel(), tri[face].ravel(), np.arange(len(face) + 1) * 3),
        shape=(len(face), len(points)),
    )
    # A pedestal gives dark materials a useful correction even when one
    # channel has almost no response. A gain bound protects the original
    # detail in deep shade, and caps the atlas encoding range.
    response = 1 + 24 / np.maximum(tint, 20)
    gain = np.zeros_like(tint)
    for scale in (0.5, 0.28, 0.16):
        residual = error - light * (mesh @ gain)
        confidence = weight[:, None] / np.sqrt(1 + (residual / scale) ** 2)
        for c in range(3):
            design = mesh.multiply(response[:, c]).tocsr()
            normal = design.T @ design.multiply(
                (confidence[:, c] * light[:, c] ** 2)[:, None]
            )
            rhs = design.T @ (confidence[:, c] * light[:, c] * error[:, c])
            matrix = (normal - edges).tocsr()
            matrix.setdiag(matrix.diagonal() + degree + 0.4)
            inv = 0.66 / matrix.diagonal()
            field = gain[:, c] / response[:, c]
            # Damped Jacobi iterations avoid large factorizations on riders.
            for _ in range(20):
                field += inv * (rhs - matrix @ field)
            gain[:, c] = (response[:, c] * field).clip(-0.33, 0.53)
    if not np.isfinite(gain).all():
        raise ValueError("Invalid diffuse correction")
    return np.ascontiguousarray(np.log1p(gain[index]), "f")


def _validate(bank, ras, settings, held):
    curve = transform(settings, settings["lut"])
    metrics = []
    for name, k in held:
        key = ras.clips[name].extras["actionId"]
        matrix = list(ras.matrices(name, k + 1))[-1]
        for d, frame in enumerate(ras.render(matrix)):
            ref = _reference(bank, key, d, k)
            pred = _rendered(curve(frame) if curve else frame)
            metrics.append(measure(ref, pred))
    return np.asarray(metrics).reshape(len(held), 16, 4)


def _rejections(before, after):
    if not np.isfinite(before).all() or not np.isfinite(after).all():
        raise ValueError("Nonfinite validation score")
    if not np.array_equal(before[:, :, [0, 3]], after[:, :, [0, 3]]):
        raise ValueError("Texture changed coverage")
    change = after[:, :, 1] - before[:, :, 1]
    checks = {
        "no color improvement": change.mean() >= -0.05,
        "direction regression": change.mean(0).max() >= 0.5,
        "individual view regression": change.max() >= 4,
        "contrast regression": (after[:, :, 2] - before[:, :, 2]).mean() >= 2,
    }
    return [reason for reason, failed in checks.items() if failed]


def prepare(bank, prior, root, *, models=None):
    """Return a rejection reason or publish the texture with its score."""
    actions = json.loads((prior / "roster.json").read_bytes())[bank]["actions"]
    src = (models or prior / "models") / (bank + ".glb")
    dest = root / "models" / src.name
    if dest.parent.resolve() in {src.parent.resolve(), (prior / "models").resolve()}:
        raise ValueError("Choose a separate output directory")
    split = _split(actions)
    decision = {"bank": bank, "accepted": False}
    dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=root) as work:
        candidate = Path(work) / src.name
        if split is not None:
            training, held = split
            settings = read(prior, bank, "light")
            shadow = read(prior, bank, "fit")["shadow"]
            keys = tuple(training) + tuple(n for n, _ in held)
            actor, doc = subset(src, keys)
            ras = _Renderer(bank, actor, settings, shadow)
            before = _validate(bank, ras, settings, held)
            gain = _fit(actor, _observe(bank, ras, training, settings))
            _replace(actor, doc, _recolor(actor, gain), candidate)
            del actor, ras, doc
            fitted, _ = subset(candidate, tuple(n for n, _ in held))
            after = _validate(
                bank, _Renderer(bank, fitted, settings, shadow), settings, held
            )
            reasons = _rejections(before, after)
            change = after[:, :, 1] - before[:, :, 1]
            decision.update(
                training=training,
                validation=held,
                views=change.size,
                before=before.mean((0, 1)).tolist(),
                after=after.mean((0, 1)).tolist(),
                worst_view=float(change.max()),
                worst_direction=float(change.mean(0).max()),
                improved_views=int((change < 0).sum()),
                error_change_by_direction=change.mean(0).tolist(),
                metrics=["iou", "rgb", "contrast", "edge"],
                accepted=not reasons,
                reason=", ".join(reasons),
            )
        else:
            decision["reason"] = "insufficient unused poses"
        if not decision["accepted"]:
            shutil.copyfile(src, candidate)
        candidate.replace(dest)
        result = root / "results" / (bank + ".texture.json")
        result.parent.mkdir(parents=True, exist_ok=True)
        tmp = Path(work) / result.name
        tmp.write_text(json.dumps(decision, indent=2))
        tmp.replace(result)
    return decision


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prior", type=Path, required=True)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--models", type=Path)
    parser.add_argument("banks", nargs="+")
    args = parser.parse_args()
    for bank in args.banks:
        stats = prepare(bank, args.prior, args.root, models=args.models)
        print(
            bank, stats["accepted"], stats.get("before"), stats.get("after"), flush=True
        )
