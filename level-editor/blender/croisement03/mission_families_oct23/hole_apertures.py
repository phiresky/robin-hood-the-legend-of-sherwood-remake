#!/usr/bin/env python3
"""Croisement03 terrain aperture receiver for the 8 'Croisement01 - hole' sites (C02 reviewed-holes-v1 method).

Each site's cap is the screen ellipse centre (x+49, y+56), radii 17 x 12 (96 segments) - the same constant
the approved C02 apertures use for this identical profile. The installed C03 terrain quad (2 triangles,
flat, height 0) is split into an 'outside' mesh plus one cap mesh per site; positions and UVs are affine
interpolations on the source triangles (exact on a planar quad). Material, sampler and image bytes are copied
verbatim. Scenes: current-original (installed triangles) and current-apertures (outside + caps). Caps carry
aperture_component / reveal_hide_when_applied (patch ids of every control at the site).
Mode C3_HOLE_MODE=coverage (v2): instead of cutting the bare ellipse, the axis-aligned box around it is tiled with
1/8-px cells; a cell belongs to the cap only if its centre is inside the ellipse AND the saved applied endpoint covers
it in the original game camera (soft z-buffer render at 8x). All other box cells stay visible terrain, so revealing
a cap never opens a see-through gap where the pit model has no surface (the approved C02 ellipse leaves 17 such
game-camera pixels per site). Cells are merged into row runs and then vertical rectangles.
C3_HOLE_LINER=1 (v3): under every site a sealed well is added - an open-top box below the terrain plane spanning the
cap box (+0.5 units), floor at y = -9 (pit bottom is -8.15), walls up to y = -0.02, one unlit flat colour (the median of
the darkest 30% of native applied-frame pit pixels inside the cap, sRGB (24, 20, 0)). Any ray entering a revealed cap
that misses the pit surface ends on the well instead of the void; intact terrain hides it everywhere else.
The y = 0 cross-section of the pit model is not a closed outline (pit_section.py: 0 closed loops in the native layer,
123 open chains in the body), so it cannot be used directly as the cut boundary.
Usage: hole_apertures.py <sites.json> <out-dir>
"""
import json, math, sys, hashlib
from pathlib import Path
import numpy as np
sys.path.insert(0, str(Path(__file__).resolve().parent))
import glbio
S = math.sin(math.radians(35))
import os
CX, CY, RX, RY = (float(v) for v in os.environ.get('C3_HOLE_ELLIPSE', '49,56,17,12').split(','))
LIB = Path('/home/phire/data/dev/2026/robin-hood-the-legend-of-sherwood/level-editor/library')
TERRAIN = LIB / '3d-assets/croisement03/croisement03-terrain/model.glb'
sha = lambda b: hashlib.sha256(b).hexdigest()


def clip(poly, a, b, keep_left=True):
    out = []
    def side(p):
        v = (b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0])
        return v if keep_left else -v
    for i in range(len(poly)):
        p, q = poly[i], poly[(i + 1) % len(poly)]
        sp, sq = side(p), side(q)
        if sp >= 0: out.append(p)
        if (sp >= 0) != (sq >= 0):
            t = sp / (sp - sq); out.append((p[0] + t * (q[0] - p[0]), p[1] + t * (q[1] - p[1])))
    return out


def convex_clip(subject, clipper):
    cx = sum(p[0] for p in clipper) / len(clipper); cy = sum(p[1] for p in clipper) / len(clipper)
    out = subject
    for i in range(len(clipper)):
        a, b = clipper[i], clipper[(i + 1) % len(clipper)]
        left = (b[0] - a[0]) * (cy - a[1]) - (b[1] - a[1]) * (cx - a[0]) >= 0
        out = clip(out, a, b, left)
        if len(out) < 3: return []
    return out


def area(p):
    return abs(sum(p[i][0] * p[(i + 1) % len(p)][1] - p[(i + 1) % len(p)][0] * p[i][1] for i in range(len(p)))) / 2 if len(p) > 2 else 0.0


def cut(poly, ell):
    cur, outside = poly, []
    for i in range(len(ell)):
        a, b = ell[i], ell[(i + 1) % len(ell)]
        o = clip(cur, a, b, False)
        if area(o) > 1e-9: outside.append(o)
        cur = clip(cur, a, b, True)
        if area(cur) < 1e-9: return outside + ([] if not o else []), []
    return outside, cur


SS = 8
def coverage_cells(applied_glb):
    import soft_render
    x0, y0 = int(math.floor(CX - RX)) - 1, int(math.floor(CY - RY)) - 1
    w, h = int(math.ceil(2 * RX)) + 3, int(math.ceil(2 * RY)) + 3
    cov = soft_render.render_many([dict(path=str(applied_glb))], [x0, y0, w, h], ss=SS)[..., 3] > 0
    ys, xs = np.mgrid[0:h * SS, 0:w * SS]
    cx = x0 + (xs + .5) / SS; cy = y0 + (ys + .5) / SS
    inside = ((cx - CX) / RX) ** 2 + ((cy - CY) / RY) ** 2 <= 1
    return (x0, y0, w, h), inside & cov, inside


def rects(mask):
    runs = []
    for r in range(mask.shape[0]):
        row = mask[r]; c = 0
        while c < len(row):
            v = row[c]; e = c
            while e < len(row) and row[e] == v: e += 1
            runs.append((r, c, e, bool(v))); c = e
    out, open_ = [], {}
    for r, c, e, v in runs:
        k = (c, e, v)
        if k in open_ and open_[k][1] == r - 1: open_[k] = (open_[k][0], r)
        else:
            if k in open_: out.append((open_[k][0], open_[k][1], c, e, v))
            open_[k] = (r, r)
    out += [(a, b, k[0], k[1], k[2]) for k, (a, b) in open_.items()]
    return out  # (row0,row1,col0,col1,is_cap)


def main():
    sites = json.loads(Path(sys.argv[1]).read_text())['sites']; out = Path(sys.argv[2]); out.mkdir(parents=True, exist_ok=True)
    doc, binc = glbio.load(TERRAIN)
    (node,) = doc['nodes']; prim = doc['meshes'][node['mesh']]['primitives'][0]
    pos = glbio.accessor(doc, binc, prim['attributes']['POSITION']).astype(float)
    uv = glbio.accessor(doc, binc, prim['attributes']['TEXCOORD_0']).astype(float)
    idx = glbio.accessor(doc, binc, prim['indices']).astype(int).reshape(-1, 3)
    assert np.abs(pos[:, 2]).max() == 0, 'terrain not planar at height 0'
    holes = []
    for s in sites:
        x, y = s['display_position']
        holes.append(dict(s, ellipse=[(x + CX + RX * math.cos(t * math.tau / 96), y + CY + RY * math.sin(t * math.tau / 96)) for t in range(96)]))
    MODE = os.environ.get('C3_HOLE_MODE', 'ellipse')
    if MODE == 'coverage':
        applied = Path(os.environ['C3_HOLE_APPLIED'])
        (bx0, by0, bw, bh), capmask, insidemask = coverage_cells(applied)
        cells = rects(capmask)
        for h in holes:
            x, y = h['display_position']
            X0, Y0, X1, Y1 = x + bx0, y + by0, x + bx0 + bw, y + by0 + bh
            h['ellipse'] = [(X1, Y0), (X1, Y1), (X0, Y1), (X0, Y0)]
            h['cells'] = [((X0 + c0 / SS, Y0 + r0 / SS), (X0 + c1 / SS, Y0 + (r1 + 1) / SS), cap) for r0, r1, c0, c1, cap in cells]
        cov_info = dict(mode='coverage', applied=str(applied), applied_sha256=sha(applied.read_bytes()), cell_size=1 / SS, box_local=[bx0, by0, bw, bh],
                        cap_cells=int(capmask.sum()), ellipse_cells=int(insidemask.sum()), ellipse_cells_without_model_surface=int((insidemask & ~capmask).sum()), rectangles=len(cells))
    else:
        cov_info = dict(mode='ellipse')
    for i, a in enumerate(holes):
        for b in holes[i + 1:]:
            dx = (a['display_position'][0] - b['display_position'][0]) / RX; dy = (a['display_position'][1] - b['display_position'][1]) / RY
            assert dx * dx + dy * dy > 4, 'overlapping apertures'
    groups = {'outside': []}; cap_area = {h['id']: 0.0 for h in holes}; err_max = 0.0
    for t in idx:
        P = pos[t]; scr = np.stack([P[:, 0], -P[:, 1] * S], 1)
        inv = np.linalg.inv(np.vstack([scr.T, np.ones(3)]))
        pieces = [('outside', [tuple(p) for p in scr])]
        for h in holes:
            nxt = []
            for tag, p in pieces:
                if tag != 'outside': nxt.append((tag, p)); continue
                o, inside = cut(p, h['ellipse']); nxt += [('outside', q) for q in o]
                if inside and 'cells' in h:
                    for (ax, ay), (bx, by), cap in h['cells']:
                        q = convex_clip([(bx, ay), (bx, by), (ax, by), (ax, ay)], inside)
                        if area(q) > 1e-12: nxt.append((h['id'] if cap else 'outside', q))
                elif inside: nxt.append((h['id'], inside))
            pieces = nxt
        tot = sum(area(p) for _, p in pieces); err_max = max(err_max, abs(tot - area([tuple(p) for p in scr])))
        for tag, p in pieces:
            if tag != 'outside': cap_area[tag] += area(p)
            for j in range(1, len(p) - 1):
                q = [p[0], p[j], p[j + 1]]
                if area(q) < 1e-9: continue
                w = np.array([inv @ np.array([v[0], v[1], 1.0]) for v in q]); assert w.min() > -1e-7
                groups.setdefault(tag, []).append((w @ P, w @ uv[t]))
    if MODE == 'coverage':
        expected = cov_info['cap_cells'] / SS / SS
    else:
        expected = area(holes[0]['ellipse'])
    for k, v in cap_area.items(): assert abs(v - expected) < 0.02, (k, v, expected)
    # build glb
    views, blob, acc, meshes = [], bytearray(), [], []
    def add(data):
        while len(blob) % 4: blob.append(0)
        views.append(dict(buffer=0, byteOffset=len(blob), byteLength=len(data))); blob.extend(data); return len(views) - 1
    def mesh(name, P, U, I):
        P = np.asarray(P, np.float32); U = np.asarray(U, np.float32); I = np.asarray(I, np.uint32)
        acc.append(dict(bufferView=add(P.tobytes()), componentType=5126, count=len(P), type='VEC3', min=P.min(0).tolist(), max=P.max(0).tolist()))
        acc.append(dict(bufferView=add(U.tobytes()), componentType=5126, count=len(U), type='VEC2'))
        acc.append(dict(bufferView=add(I.tobytes()), componentType=5125, count=len(I), type='SCALAR'))
        meshes.append(dict(name=name, primitives=[dict(attributes=dict(POSITION=len(acc) - 3, TEXCOORD_0=len(acc) - 2), indices=len(acc) - 1, material=0)]))
        return len(meshes) - 1
    m_orig = mesh('ground', pos, uv, idx.ravel())
    def tri_mesh(name, rows):
        P = np.array([r[0] for r in rows]).reshape(-1, 3); U = np.array([r[1] for r in rows]).reshape(-1, 2)
        return mesh(name, P, U, np.arange(len(P)))
    m_out = tri_mesh('ground', groups['outside'])
    nodes = [dict(name='ground', mesh=m_orig), dict(name='ground', mesh=m_out, children=[])]
    for h in holes:
        nodes[1]['children'].append(len(nodes))
        nodes.append(dict(name='ground / ' + h['id'], mesh=tri_mesh('ground / ' + h['id'], groups[h['id']]),
                          extras=dict(aperture_component=h['id'], aperture_source_node=0, reveal_hide_when_applied=h['patches'])))
    if os.environ.get('C3_HOLE_LINER') == '1':
        assert MODE == 'coverage'
        lin = [((24 / 255) ** 2.2), ((20 / 255) ** 2.2), 0.0]
        doc['materials'] = list(doc['materials']) + [dict(name='c3-hole-sealed-well (inferred, flat)', doubleSided=True, extensions=dict(KHR_materials_unlit={}),
                                                          pbrMetallicRoughness=dict(baseColorFactor=[*lin, 1.0], metallicFactor=0, roughnessFactor=1))]
        for h in holes:
            x, y = h['display_position']
            xa, xb = x + bx0 - .5, x + bx0 + bw + .5; za, zb = (y + by0 - .5) / S, (y + by0 + bh + .5) / S
            top, bot = -0.02, -9.0
            # Z-up stored coordinates like the terrain: (x, -depth, height)
            c = [(xa, -za), (xb, -za), (xb, -zb), (xa, -zb)]
            P = [(px, py, top) for px, py in c] + [(px, py, bot) for px, py in c]
            I = []
            for i in range(4):
                j = (i + 1) % 4; I += [i, j, 4 + j, i, 4 + j, 4 + i]
            I += [4, 5, 6, 4, 6, 7]
            Pa = np.asarray(P, np.float32); Ia = np.asarray(I, np.uint32)
            acc.append(dict(bufferView=add(Pa.tobytes()), componentType=5126, count=len(Pa), type='VEC3', min=Pa.min(0).tolist(), max=Pa.max(0).tolist()))
            acc.append(dict(bufferView=add(Ia.tobytes()), componentType=5125, count=len(Ia), type='SCALAR'))
            meshes.append(dict(name='sealed well / ' + h['id'], primitives=[dict(attributes=dict(POSITION=len(acc) - 2), indices=len(acc) - 1, material=len(doc['materials']) - 1)]))
            nodes[1]['children'].append(len(nodes)); nodes.append(dict(name='sealed well / ' + h['id'], mesh=len(meshes) - 1, extras=dict(sealed_well_for=h['id'])))
        cov_info['sealed_well'] = dict(color_srgb=[24, 20, 0], floor=-9.0, top=-0.02, margin=0.5)
    r = [-0.7071067811865476, 0, 0, 0.7071067811865476]
    nodes += [dict(name='Current original croisement03-terrain placement', children=[0], translation=[0.0, 0.0, 0.0]),
              dict(name='Current original croisement03-terrain', children=[len(nodes)], rotation=r)]
    nodes += [dict(name='Current apertures croisement03-terrain placement', children=[1], translation=[0.0, 0.0, 0.0]),
              dict(name='Current apertures croisement03-terrain', children=[len(nodes)], rotation=r)]
    img = doc['images'][0]; iv = add(glbio.view_bytes(doc, binc, img['bufferView']))
    ndoc = dict(asset=dict(version='2.0', generator='c3 mission-families-oct23-v1 hole_apertures.py'), extensionsUsed=doc.get('extensionsUsed', []),
                scene=0, scenes=[dict(name='current-original', nodes=[len(nodes) - 3]), dict(name='current-apertures', nodes=[len(nodes) - 1])],
                nodes=nodes, meshes=meshes, materials=doc['materials'], textures=doc['textures'], samplers=doc['samplers'],
                images=[dict(img, bufferView=iv)], accessors=acc, bufferViews=views, buffers=[dict(byteLength=len(blob))])
    f = out / 'croisement03-terrain-apertures.glb'; glbio.write(f, ndoc, bytes(blob))
    rep = dict(aperture=cov_info, ellipse=dict(center_offset=[CX, CY], radii=[RX, RY], segments=96), status='C03_HOLE_APERTURE_CANDIDATE_NOT_APPROVED', method=__doc__, terrain=dict(path=str(TERRAIN.relative_to(LIB)), sha256=sha(TERRAIN.read_bytes())),
               output=dict(path=str(f), sha256=sha(f.read_bytes())), image_bytes_identical=True,
               guards=dict(source_triangles=len(idx), outside_triangles=len(groups['outside']), cap_triangles={k: len(v) for k, v in groups.items() if k != 'outside'},
                           max_projected_area_error=err_max, cap_projected_areas=cap_area, expected_cap_area=expected))
    (out / 'apertures-report.json').write_text(json.dumps(rep, indent=1) + '\n'); print(json.dumps(rep['guards']), rep['output']['sha256'])


if __name__ == '__main__':
    main()
