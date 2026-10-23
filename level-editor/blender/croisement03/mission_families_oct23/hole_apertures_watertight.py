#!/usr/bin/env python3
"""Croisement03 terrain aperture receiver v4: watertight tessellation + coverage-limited caps + sealed wells.

The installed C03 terrain is one flat textured rectangle (2 triangles, height 0, u = x/1408, v = screen_y/960).
Everything is built on the exact 1/8-px lattice (integer coordinates in eighths):
 - per site, an axis-aligned box around the cap ellipse (centre (x+49, y+56), radii 17 x 12) is tiled with 1/8-px cells;
   a cell is CAP (hidden when the site's patch applies) iff its centre is inside the ellipse AND the saved applied endpoint
   covers it in the original game camera (8x z-buffer). Cells are merged into rectangles;
 - the rest of the terrain is a global break-grid of rectangles (all box edges extended), so no outer rectangle crosses a box;
 - every rectangle is triangulated as a fan from its centre through ALL lattice vertices lying on its boundary (corners of any
   neighbouring rectangle), so there are no T-junctions and no cracks anywhere on the plane;
 - under each site a sealed well (open-top box, +0.5 margin, floor y = -9, walls to y = -0.02, unlit flat sRGB (24, 20, 0),
   the median of the darkest 30% of native applied pit pixels inside the cap) catches rays that enter a revealed cap and miss
   the pit surface. The pit model's own y = 0 section is not closed (pit_section.py), so it cannot serve as the cut.
Scenes: current-original (installed triangles, verbatim) and current-apertures. Material/sampler/image bytes copied verbatim.
Usage: hole_apertures_watertight.py <sites.json> <applied.glb> <out-dir>
"""
import json, math, sys, hashlib
from pathlib import Path
import numpy as np
sys.path.insert(0, str(Path(__file__).resolve().parent))
import glbio, soft_render
S = math.sin(math.radians(35)); E = 8
LIB = Path('/home/phire/data/dev/2026/robin-hood-the-legend-of-sherwood/level-editor/library')
TERRAIN = LIB / '3d-assets/croisement03/croisement03-terrain/model.glb'
CX, CY, RX, RY = 49, 56, 17, 12
sha = lambda b: hashlib.sha256(b).hexdigest()


def merge(mask):
    """Row runs merged vertically -> (r0, r1_exclusive, c0, c1, value)."""
    out, open_ = [], {}
    for r in range(mask.shape[0]):
        row = mask[r]; c = 0; seen = set()
        while c < len(row):
            v = bool(row[c]); e = c
            while e < len(row) and row[e] == v: e += 1
            k = (c, e, v); seen.add(k)
            if k in open_ and open_[k][1] == r: open_[k] = (open_[k][0], r + 1)
            else:
                if k in open_: out.append((*open_[k], c, e, v))
                open_[k] = (r, r + 1)
            c = e
        for k in [k for k in open_ if k not in seen]:
            out.append((*open_[k], *k)); del open_[k]
    out += [(a, b, *k) for k, (a, b) in open_.items()]
    return out


def main():
    sites = json.loads(Path(sys.argv[1]).read_text())['sites']; applied = Path(sys.argv[2]); out = Path(sys.argv[3]); out.mkdir(parents=True, exist_ok=False)
    doc, binc = glbio.load(TERRAIN)
    (node,) = doc['nodes']; prim = doc['meshes'][node['mesh']]['primitives'][0]
    pos0 = glbio.accessor(doc, binc, prim['attributes']['POSITION']).astype(float); uv0 = glbio.accessor(doc, binc, prim['attributes']['TEXCOORD_0']).astype(float)
    idx0 = glbio.accessor(doc, binc, prim['indices']).astype(int)
    MW, MH = 1408, 960
    assert np.allclose(pos0[:, 2], 0) and np.allclose(uv0[:, 0], pos0[:, 0] / MW) and np.allclose(uv0[:, 1], -pos0[:, 1] * S / MH, atol=1e-6)
    # coverage cells (sprite-local)
    bx0, by0 = int(math.floor(CX - RX)) - 1, int(math.floor(CY - RY)) - 1; bw, bh = int(math.ceil(2 * RX)) + 3, int(math.ceil(2 * RY)) + 3
    cov = soft_render.render_many([dict(path=str(applied))], [bx0, by0, bw, bh], ss=E)[..., 3] > 0
    ys, xs = np.mgrid[0:bh * E, 0:bw * E]; cx = bx0 + (xs + .5) / E; cy = by0 + (ys + .5) / E
    ell = ((cx - CX) / RX) ** 2 + ((cy - CY) / RY) ** 2 <= 1; capmask = ell & cov
    cells = merge(capmask)
    rects = []  # (x0, y0, x1, y1) in eighths, tag
    xb, yb = {0, MW * E}, {0, MH * E}
    for s in sites:
        x, y = s['display_position']; X0, Y0 = (x + bx0) * E, (y + by0) * E; X1, Y1 = X0 + bw * E, Y0 + bh * E
        assert 0 <= X0 and X1 <= MW * E and 0 <= Y0 and Y1 <= MH * E
        xb |= {X0, X1}; yb |= {Y0, Y1}; s['_box'] = (X0, Y0, X1, Y1)
        for r0, r1, c0, c1, v in cells:
            rects.append(((X0 + c0, Y0 + r0, X0 + c1, Y0 + r1), s['id'] if v else 'outside'))
    xb, yb = sorted(xb), sorted(yb)
    for i in range(len(xb) - 1):
        for j in range(len(yb) - 1):
            r = (xb[i], yb[j], xb[i + 1], yb[j + 1]); mx, my = (r[0] + r[2]) / 2, (r[1] + r[3]) / 2
            if any(b[0] <= mx <= b[2] and b[1] <= my <= b[3] for b in (s['_box'] for s in sites)): continue
            rects.append((r, 'outside'))
    for s in sites:
        for a, b in zip(sites, sites):
            pass
    # overlap guard (boxes must be disjoint)
    for i, a in enumerate(sites):
        for b in sites[i + 1:]:
            A, B = a['_box'], b['_box']; assert A[2] <= B[0] or B[2] <= A[0] or A[3] <= B[1] or B[3] <= A[1], 'overlapping site boxes'
    # area guard
    tot = sum((r[2] - r[0]) * (r[3] - r[1]) for r, _ in rects); assert tot == MW * E * MH * E, (tot, MW * E * MH * E)
    # boundary vertices: all rect corners; index by edge lines
    corners = np.array(sorted({(r[0], r[1]) for r, _ in rects} | {(r[2], r[1]) for r, _ in rects} | {(r[2], r[3]) for r, _ in rects} | {(r[0], r[3]) for r, _ in rects}), np.int64)
    byx, byy = {}, {}
    for cx_, cy_ in corners: byx.setdefault(int(cx_), []).append(int(cy_)); byy.setdefault(int(cy_), []).append(int(cx_))
    for d_ in (byx, byy):
        for k in d_: d_[k] = np.array(sorted(d_[k]))
    def ring(r):
        x0, y0, x1, y1 = r
        def between(arr, a, b): return [int(v) for v in arr[(arr > a) & (arr < b)]]
        top = [(x, y0) for x in [x0] + between(byy[y0], x0, x1)]
        right = [(x1, y) for y in [y0] + between(byx[x1], y0, y1)]
        bottom = [(x, y1) for x in [x1] + between(byy[y1], x0, x1)[::-1]]
        left = [(x0, y) for y in [y1] + between(byx[x0], y0, y1)[::-1]]
        return top + right + bottom + left
    groups = {}; extra = 0
    for r, tag in rects:
        rg = ring(r)
        if len(rg) == 4:
            tris = [(rg[0], rg[1], rg[2]), (rg[0], rg[2], rg[3])]
        else:
            c = ((r[0] + r[2]) / 2, (r[1] + r[3]) / 2); extra += 1
            tris = [(c, rg[k], rg[(k + 1) % len(rg)]) for k in range(len(rg))]
        groups.setdefault(tag, []).extend(tris)
    def to3d(p):  # eighths -> Z-up stored terrain coords + uv
        X, Y = p[0] / E, p[1] / E; return (X, -Y / S, 0.0), (X / MW, Y / MH)
    views, blob, acc, meshes = [], bytearray(), [], []
    def add(data):
        while len(blob) % 4: blob.append(0)
        views.append(dict(buffer=0, byteOffset=len(blob), byteLength=len(data))); blob.extend(data); return len(views) - 1
    def mesh(name, P, U, I, material=0):
        P = np.asarray(P, np.float32); I = np.asarray(I, np.uint32)
        acc.append(dict(bufferView=add(P.tobytes()), componentType=5126, count=len(P), type='VEC3', min=P.min(0).tolist(), max=P.max(0).tolist()))
        attrs = dict(POSITION=len(acc) - 1)
        if U is not None:
            U = np.asarray(U, np.float32); acc.append(dict(bufferView=add(U.tobytes()), componentType=5126, count=len(U), type='VEC2')); attrs['TEXCOORD_0'] = len(acc) - 1
        acc.append(dict(bufferView=add(I.tobytes()), componentType=5125, count=len(I), type='SCALAR'))
        meshes.append(dict(name=name, primitives=[dict(attributes=attrs, indices=len(acc) - 1, material=material)])); return len(meshes) - 1
    def tri_mesh(name, tris):
        vid, P, U, I = {}, [], [], []
        for t in tris:
            # orient counter-clockwise in screen (consistent winding; material is double sided anyway)
            for p in t:
                if p not in vid: vid[p] = len(P); a, b = to3d(p); P.append(a); U.append(b)
                I.append(vid[p])
        return mesh(name, P, U, I)
    m_orig = mesh('ground', pos0, uv0, idx0)
    nodes = [dict(name='ground', mesh=m_orig), dict(name='ground', mesh=tri_mesh('ground', groups['outside']), children=[])]
    lin = [(24 / 255) ** 2.2, (20 / 255) ** 2.2, 0.0]
    mats = list(doc['materials']) + [dict(name='c3-hole-sealed-well (inferred, flat)', doubleSided=True, extensions=dict(KHR_materials_unlit={}),
                                          pbrMetallicRoughness=dict(baseColorFactor=[*lin, 1.0], metallicFactor=0, roughnessFactor=1))]
    for s in sites:
        nodes[1]['children'].append(len(nodes))
        nodes.append(dict(name='ground / ' + s['id'], mesh=tri_mesh('ground / ' + s['id'], groups[s['id']]),
                          extras=dict(aperture_component=s['id'], aperture_source_node=0, reveal_hide_when_applied=s['patches'])))
        X0, Y0, X1, Y1 = (v / E for v in s['_box']); xa, xb_, za, zb = X0 - .5, X1 + .5, (Y0 - .5) / S, (Y1 + .5) / S
        c = [(xa, -za), (xb_, -za), (xb_, -zb), (xa, -zb)]; P = [(px, py, -0.02) for px, py in c] + [(px, py, -9.0) for px, py in c]
        I = sum(([i, (i + 1) % 4, 4 + (i + 1) % 4, i, 4 + (i + 1) % 4, 4 + i] for i in range(4)), []) + [4, 5, 6, 4, 6, 7]
        nodes[1]['children'].append(len(nodes)); nodes.append(dict(name='sealed well / ' + s['id'], mesh=mesh('sealed well / ' + s['id'], P, None, I, material=len(mats) - 1), extras=dict(sealed_well_for=s['id'])))
    rot = [-0.7071067811865476, 0, 0, 0.7071067811865476]
    nodes += [dict(name='Current original croisement03-terrain placement', children=[0], translation=[0.0, 0.0, 0.0]), dict(name='Current original croisement03-terrain', children=[len(nodes)], rotation=rot)]
    nodes += [dict(name='Current apertures croisement03-terrain placement', children=[1], translation=[0.0, 0.0, 0.0]), dict(name='Current apertures croisement03-terrain', children=[len(nodes)], rotation=rot)]
    img = doc['images'][0]; iv = add(glbio.view_bytes(doc, binc, img['bufferView']))
    ndoc = dict(asset=dict(version='2.0', generator='c3 mission-families-oct23-v2 hole_apertures_watertight.py'), extensionsUsed=doc.get('extensionsUsed', []),
                scene=0, scenes=[dict(name='current-original', nodes=[len(nodes) - 3]), dict(name='current-apertures', nodes=[len(nodes) - 1])],
                nodes=nodes, meshes=meshes, materials=mats, textures=doc['textures'], samplers=doc['samplers'],
                images=[dict(img, bufferView=iv)], accessors=acc, bufferViews=views, buffers=[dict(byteLength=len(blob))])
    f = out / 'croisement03-terrain-apertures.glb'; glbio.write(f, ndoc, bytes(blob))
    cap_px = {s['id']: sum((r[2] - r[0]) * (r[3] - r[1]) for r, t in rects if t == s['id']) / E / E for s in sites}
    rep = dict(status='C03_HOLE_APERTURE_V4_CANDIDATE_NOT_APPROVED', method=__doc__, terrain=dict(path=str(TERRAIN.relative_to(LIB)), sha256=sha(TERRAIN.read_bytes())),
               applied=dict(path=str(applied), sha256=sha(applied.read_bytes())), output=dict(path=str(f), sha256=sha(f.read_bytes())),
               box_local=[bx0, by0, bw, bh], cap_cells=int(capmask.sum()), ellipse_cells=int(ell.sum()), ellipse_cells_without_model_surface=int((ell & ~capmask).sum()),
               rectangles=len(rects), fan_rectangles=extra, triangles={k: len(v) for k, v in groups.items()}, area_closure_exact=True, cap_projected_area_px=cap_px,
               sealed_well=dict(color_srgb=[24, 20, 0], floor=-9.0, top=-0.02, margin=0.5))
    (out / 'apertures-report.json').write_text(json.dumps(rep, indent=1) + '\n'); print(json.dumps({k: rep[k] for k in ('rectangles', 'fan_rectangles', 'triangles', 'cap_cells')}), rep['output']['sha256'])


if __name__ == '__main__':
    main()
