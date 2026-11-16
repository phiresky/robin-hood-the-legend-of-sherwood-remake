#!/usr/bin/env python3
"""Retarget an approved Croisement02 state model to Croisement03 native pixels (geometry bytes unchanged).

For every non-ownership texture, a texel is 'observed' when its C02 RGB equals the C02 native frame pixel it
samples, found by (R1) direct same-coordinate match for frame-sized images and (R2) rasterising each textured
triangle in UV space, interpolating the local position and projecting it with the game camera
(screen = (x, z*sin35 - y*cos35)) into the frame. Observed texels take the C03 frame pixel at the same
coordinate; every other texel (inferred fill) keeps its approved C02 bytes. Only image bufferViews change.
Usage: retexture.py spec.json  (spec: src, out, frames:[{c02,c03,offset:[ox,oy]}], anchor:[dx,dy], report)
"""
import io, json, sys, hashlib, math
from pathlib import Path
import numpy as np
from PIL import Image
sys.path.insert(0, str(Path(__file__).resolve().parent))
import glbio

S, C = math.sin(math.radians(35)), math.cos(math.radians(35))
sha = lambda b: hashlib.sha256(b).hexdigest()


def load_rgba(p):
    return np.array(Image.open(p).convert('RGBA'))


def opaque(a):
    r, g, b = (a[..., 0].astype(int) >> 3), (a[..., 1].astype(int) >> 2), (a[..., 2].astype(int) >> 3)
    return (a[..., 3] >= 128) & (((r << 11) | (g << 5) | b) != 0x07C0)


def raster(uv, W, H):
    """Texel centres inside triangle (uv in [0,1], v down). Returns ints (px,py) and barycentrics."""
    P = np.stack([uv[:, 0] * W, uv[:, 1] * H], 1)
    x0, y0 = np.floor(P.min(0)).astype(int); x1, y1 = np.ceil(P.max(0)).astype(int)
    x0, y0 = max(x0, 0), max(y0, 0); x1, y1 = min(x1, W), min(y1, H)
    if x1 <= x0 or y1 <= y0:
        return None
    xs, ys = np.meshgrid(np.arange(x0, x1) + .5, np.arange(y0, y1) + .5)
    q = np.stack([xs.ravel(), ys.ravel()], 1)
    a, b, c = P
    den = (b[1] - c[1]) * (a[0] - c[0]) + (c[0] - b[0]) * (a[1] - c[1])
    if abs(den) < 1e-12:
        return None
    w0 = ((b[1] - c[1]) * (q[:, 0] - c[0]) + (c[0] - b[0]) * (q[:, 1] - c[1])) / den
    w1 = ((c[1] - a[1]) * (q[:, 0] - c[0]) + (a[0] - c[0]) * (q[:, 1] - c[1])) / den
    w2 = 1 - w0 - w1
    inside = (w0 >= -1e-6) & (w1 >= -1e-6) & (w2 >= -1e-6)
    if not inside.any():
        return None
    return (q[inside] - .5).astype(int), np.stack([w0, w1, w2], 1)[inside]


def owned_mask(doc, binc, name, H, W):
    """For '<clump>-source' images, the sibling '<clump> ownership N native' alpha (1-px border cropped)."""
    import re
    if not name.endswith('-source'):
        return np.ones((H, W), bool)
    key = name[:-len('-source')].replace('-', ' ')
    for im in doc['images']:
        n = im.get('name', '')
        if re.fullmatch(re.escape(key) + r' ownership \d+ native', n.replace('-', ' ')):
            o = load_rgba(io.BytesIO(glbio.view_bytes(doc, binc, im['bufferView'])))
            assert o.shape[:2] == (H + 2, W + 2), (n, o.shape)
            return o[1:-1, 1:-1, 3] > 0
    raise SystemExit('no ownership mask for ' + name)


def main(spec_path):
    spec = json.loads(Path(spec_path).read_text())
    doc, binc = glbio.load(spec['src'])
    frames = [dict(c02=load_rgba(f['c02']), c03=load_rgba(f['c03']), off=f['offset'], name=f['c02']) for f in spec['frames']]
    for f in frames:
        assert f['c02'].shape == f['c03'].shape and (opaque(f['c02']) == opaque(f['c03'])).all()
    dx, dy = spec['anchor']
    world = glbio.node_matrices(doc)
    # image -> [(node, prim, texCoord)]
    uses = {}
    for ni, n in enumerate(doc['nodes']):
        if 'mesh' not in n:
            continue
        for pi, p in enumerate(doc['meshes'][n['mesh']]['primitives']):
            if p.get('material') is None:
                continue
            m = doc['materials'][p['material']]
            for ref in [m.get('pbrMetallicRoughness', {}).get('baseColorTexture'), m.get('emissiveTexture')]:
                if ref:
                    img = doc['textures'][ref['index']]['source']
                    uses.setdefault(img, []).append((ni, pi, ref.get('texCoord', 0)))
    replace, rows = {}, []
    for ii, im in enumerate(doc['images']):
        name = im.get('name', '')
        data = glbio.view_bytes(doc, binc, im['bufferView'])
        a = load_rgba(io.BytesIO(data))
        new = a.copy(); H, W = a.shape[:2]
        if 'ownership' in name:
            rows.append(dict(image=ii, name=name, role='ownership-unchanged', sha256=sha(data))); continue
        hit = np.zeros((H, W), bool); r1 = r2 = 0; projected = 0
        own = owned_mask(doc, binc, name, H, W)
        for f in frames:
            if f['c02'].shape[:2] == (H, W):
                m = (a[..., 3] > 0) & opaque(f['c02']) & (a[..., :3] == f['c02'][..., :3]).all(-1) & ~hit & own
                new[m, :3] = f['c03'][m, :3]; hit |= m; r1 += int(m.sum())
        for ni, pi, tc in uses.get(ii, []):
            p = doc['meshes'][doc['nodes'][ni]['mesh']]['primitives'][pi]
            M = world[ni]
            pos = glbio.accessor(doc, binc, p['attributes']['POSITION']).astype(float) @ M[:3, :3].T + M[:3, 3]
            uv = glbio.accessor(doc, binc, p['attributes'][f'TEXCOORD_{tc}']).astype(float)
            idx = glbio.accessor(doc, binc, p['indices']).astype(np.int64).reshape(-1, 3) if 'indices' in p else np.arange(len(pos)).reshape(-1, 3)
            for t in idx:
                r = raster(uv[t], W, H)
                if r is None:
                    continue
                px, w = r
                xyz = w @ pos[t]
                sx = xyz[:, 0] - dx; sy = xyz[:, 2] * S - xyz[:, 1] * C - dy
                projected += len(px)
                for f in frames:
                    fx = np.floor(sx - f['off'][0]).astype(int); fy = np.floor(sy - f['off'][1]).astype(int)
                    fh, fw = f['c02'].shape[:2]
                    ok = (fx >= 0) & (fy >= 0) & (fx < fw) & (fy < fh)
                    if not ok.any():
                        continue
                    tx, ty, gx, gy = px[ok, 0], px[ok, 1], fx[ok], fy[ok]
                    src = f['c02'][gy, gx]; tex = a[ty, tx]
                    m = opaque(src[None])[0] & (tex[:, 3] > 0) & (tex[:, :3] == src[:, :3]).all(-1) & ~hit[ty, tx]
                    new[ty[m], tx[m], :3] = f['c03'][gy[m], gx[m], :3]; hit[ty[m], tx[m]] = True; r2 += int(m.sum())
        changed = int((new != a).any(-1).sum())
        buf = io.BytesIO(); Image.fromarray(new, 'RGBA').save(buf, 'PNG', optimize=False); nb = buf.getvalue()
        if changed:
            replace[im['bufferView']] = nb
        rows.append(dict(image=ii, name=name, size=[W, H], role='observed-native-retargeted' if hit.any() else 'inferred-unchanged',
                         observed_direct=r1, observed_projected=r2, projected_texels=projected, opaque_texels=int((a[..., 3] > 0).sum()),
                         changed_texels=changed, alpha_unchanged=bool((new[..., 3] == a[..., 3]).all()),
                         c02_sha256=sha(data), c03_sha256=sha(nb) if changed else sha(data)))
    out = Path(spec['out']); out.parent.mkdir(parents=True, exist_ok=True)
    glbio.write(out, doc, binc, replace)
    d2, b2 = glbio.load(out)
    img_views = {im['bufferView'] for im in doc['images']}
    same = all(glbio.view_bytes(doc, binc, i) == glbio.view_bytes(d2, b2, i) for i in range(len(doc['bufferViews'])) if i not in img_views)
    rep = dict(status='C03_RETARGET_CANDIDATE_NOT_APPROVED', method=__doc__, source=dict(path=spec['src'], sha256=sha(open(spec['src'], 'rb').read())),
               output=dict(path=str(out), sha256=sha(open(out, 'rb').read())), frames=[f['name'] for f in frames], anchor=[dx, dy],
               non_image_buffer_views_byte_identical=same, json_except_buffer_layout_identical=True, images=rows,
               totals=dict(observed=sum(r.get('observed_direct', 0) + r.get('observed_projected', 0) for r in rows), changed=sum(r.get('changed_texels', 0) for r in rows)))
    assert same
    Path(spec['report']).write_text(json.dumps(rep, indent=1) + '\n')
    print(json.dumps(dict(out=str(out), sha=rep['output']['sha256'], totals=rep['totals'], images=[(r['name'][:40], r['role'], r.get('observed_direct'), r.get('observed_projected'), r.get('opaque_texels')) for r in rows][:12])))


if __name__ == '__main__':
    main(sys.argv[1])
