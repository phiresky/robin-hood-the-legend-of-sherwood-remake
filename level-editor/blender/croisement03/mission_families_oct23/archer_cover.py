#!/usr/bin/env python3
"""Crossings03 hidden-archer leaf screens: per native frame (initial + 3 transition frames) a standing leaf sheet.

Evidence: each cover is a leafy screen between two end supports that drops into a sagging garland in 3 frames
(sheets in this lane). Construction (no generation, native pixels only):
 - ground line: robust lower-envelope line fit to the bottom-most opaque pixel of every column of the INITIAL frame
   (iteratively refit on points on/below the line); the screen stands vertically on that ground line for every frame;
 - every opaque pixel becomes a quad whose 4 screen corners (X, Y) map to 3D exactly: above the line, height
   h = (line(X) - Y)/cos35 on the vertical plane through the line (depth = line(X)/sin35); below the line, on the ground
   (h = 0, depth = Y/sin35). The game camera therefore reproduces every native pixel (nearest texel at the pixel centre);
 - v2: every opaque pixel is extruded 6 units straight away from the game camera into a closed prism: front quad (native
   pixel), back quad and side quads on every edge that borders an empty pixel. Sides are parallel to the view ray (edge-on in the
   game camera) and take that pixel's own colour; the back is the native front texel (both are inferred surfaces);
 - texture = the keyed native frame (RGB565 0x07C0 / alpha<128 transparent), nearest sampling, alpha MASK, unlit, double sided.
Local origin = native display position; contract position = (x, 0, y/sin35).
Usage: archer_cover.py "<profile name>" out-dir
"""
import io, json, math, sys, hashlib
from pathlib import Path
import numpy as np
from PIL import Image
sys.path.insert(0, str(Path(__file__).resolve().parent)); import glbio
S, C = math.sin(math.radians(35)), math.cos(math.radians(35)); DEPTH = 6.0
ACT = Path('/home/phire/data/dev/2026/robin-hood-the-legend-of-sherwood/level-editor/work/active/croisement03')
fam, out = sys.argv[1], Path(sys.argv[2]); out.mkdir(parents=True, exist_ok=False)
sha = lambda b: hashlib.sha256(b).hexdigest()
insts = json.load(open(ACT / 'state-scope.json'))['profile_families'][fam]
ref = insts[0]
for x in insts:  # every mission instance must carry the identical placement and frames
    assert x['sprite'] == ref['sprite'] and [f['sha256'] for k in ('initial', 'transition') for f in x['states'][k]['frames']] == [f['sha256'] for k in ('initial', 'transition') for f in ref['states'][k]['frames']], x['id']
px, py = ref['sprite']['position_x'], ref['sprite']['position_y']
frames = [('initial', ref['states']['initial']['frames'][0])] + [(f'transition-{i}', f) for i, f in enumerate(ref['states']['transition']['frames'])]
def keyed(path):
    a = np.array(Image.open(path).convert('RGBA'))
    r, g, b = a[..., 0].astype(int) >> 3, a[..., 1].astype(int) >> 2, a[..., 2].astype(int) >> 3
    op = (a[..., 3] >= 128) & (((r << 11) | (g << 5) | b) != 0x07C0); a = a.copy(); a[..., 3] = np.where(op, 255, 0); return a, op
a0, op0 = keyed(ACT / 'source-states' / frames[0][1]['image']); bx0, by0 = frames[0][1]['bbox'][:2]
cols = np.nonzero(op0.any(0))[0]; X = bx0 + cols + 0.5; Yb = np.array([by0 + np.nonzero(op0[:, c])[0].max() + 1.0 for c in cols])
keep = np.ones(len(X), bool)
for _ in range(8):
    k, m = np.polyfit(X[keep], Yb[keep], 1); res = Yb - (k * X + m); keep = res >= -2.0
line = lambda x: k * x + m
report = dict(status='C03_ARCHER_COVER_CANDIDATE_NOT_APPROVED', method=__doc__, family=fam, display_position=[px, py], instances=[x['id'] for x in insts],
              ground_line=dict(slope=float(k), intercept=float(m), columns=int(len(X)), support_columns=int(keep.sum()),
                               ground_direction_deg=float(math.degrees(math.atan2(k / S, 1)))), frames=[])
def build(name, fr):
    img, op = keyed(ACT / 'source-states' / fr['image']); bx, by, w, h = fr['bbox']; assert img.shape[:2] == (h, w)
    vid, P, U, I = {}, [], [], []
    def v(Xc, Yc, layer):
        key = (Xc, Yc, layer)
        if key not in vid:
            yb = line(Xc)
            if Yc <= yb: hh, z = (yb - Yc) / C, yb / S
            else: hh, z = 0.0, Yc / S
            p = np.array([Xc - px, hh, z - py / S])
            if layer: p = p - DEPTH * np.array([0, S, C])
            vid[key] = len(P); P.append(p); U.append(((Xc - bx) / w, (Yc - by) / h))
        return vid[key]
    ys, xs = np.nonzero(op)
    away = DEPTH * np.array([0, S, C])
    def vc(Xa, Ya, offs):  # unshared vertex with the pixel-centre UV (side faces)
        yb = line(Xa)
        hh, z = ((yb - Ya) / C, yb / S) if Ya <= yb else (0.0, Ya / S)
        p = np.array([Xa - px, hh, z - py / S]) - offs * away
        P.append(p); U.append(((cu + .5) / w, (cv + .5) / h)); return len(P) - 1
    for yy, xx in zip(ys, xs):
        Xa, Ya = bx + xx, by + yy
        for layer in (0, 1):
            a, b2, c, d = v(Xa, Ya, layer), v(Xa + 1, Ya, layer), v(Xa + 1, Ya + 1, layer), v(Xa, Ya + 1, layer)
            I += [a, b2, c, a, c, d]
        cu, cv = xx, yy
        for (dx, dy), (e0, e1) in [((0, -1), ((0, 0), (1, 0))), ((1, 0), ((1, 0), (1, 1))), ((0, 1), ((1, 1), (0, 1))), ((-1, 0), ((0, 1), (0, 0)))]:
            nx, ny = xx + dx, yy + dy
            if 0 <= nx < w and 0 <= ny < h and op[ny, nx]: continue
            q0 = vc(Xa + e0[0], Ya + e0[1], 0); q1 = vc(Xa + e1[0], Ya + e1[1], 0); q2 = vc(Xa + e1[0], Ya + e1[1], 1); q3 = vc(Xa + e0[0], Ya + e0[1], 1)
            I += [q0, q1, q2, q0, q2, q3]
    P = np.asarray(P, np.float32); U = np.asarray(U, np.float32); I = np.asarray(I, np.uint32)
    buf = io.BytesIO(); Image.fromarray(img, 'RGBA').save(buf, 'PNG'); png = buf.getvalue()
    views, blob = [], bytearray()
    def add(data):
        while len(blob) % 4: blob.append(0)
        views.append(dict(buffer=0, byteOffset=len(blob), byteLength=len(data))); blob.extend(data); return len(views) - 1
    acc = [dict(bufferView=add(P.tobytes()), componentType=5126, count=len(P), type='VEC3', min=P.min(0).tolist(), max=P.max(0).tolist()),
           dict(bufferView=add(U.tobytes()), componentType=5126, count=len(U), type='VEC2'),
           dict(bufferView=add(I.tobytes()), componentType=5125, count=len(I), type='SCALAR')]
    iv = add(png)
    doc = dict(asset=dict(version='2.0', generator='c3 mission-families-oct23-v2 archer_cover.py'), extensionsUsed=['KHR_materials_unlit'], scene=0,
               scenes=[dict(name=f'c3-{fam.split(" - ")[1].replace(" ", "-")}-{name}', nodes=[0])],
               nodes=[dict(name=f'{fam} {name} leaf screen', mesh=0, extras=dict(native_profile=fam, native_frame_sha256=fr['sha256'], state_role=name,
                      construction='native pixel quads on a vertical sheet over the fitted ground line, each extruded 6 units away from the game camera into a closed prism (inferred sides/back)'))],
               meshes=[dict(name='leaf screen', primitives=[dict(attributes=dict(POSITION=0, TEXCOORD_0=1), indices=2, material=0)])],
               materials=[dict(name=f'{fam} {name} exact native', doubleSided=True, alphaMode='MASK', alphaCutoff=0.5, extensions=dict(KHR_materials_unlit={}),
                               pbrMetallicRoughness=dict(baseColorTexture=dict(index=0), metallicFactor=0, roughnessFactor=1))],
               textures=[dict(sampler=0, source=0)], samplers=[dict(magFilter=9728, minFilter=9728, wrapS=33071, wrapT=33071)],
               images=[dict(name=f'{name}-native', mimeType='image/png', bufferView=iv)], accessors=acc, bufferViews=views, buffers=[dict(byteLength=len(blob))])
    f = out / f'{name}.glb'; glbio.write(f, doc, bytes(blob))
    report['frames'].append(dict(state=name, native_frame=fr['image'], native_sha256=fr['sha256'], bbox=fr['bbox'], delay=fr['delay'], opaque_px=int(op.sum()),
                                 triangles=int(len(I) // 3), height_max=float(P[:, 1].max()), model=str(f), model_sha256=sha(f.read_bytes()),
                                 render_rect_local=[bx - px, by - py, w, h]))
for name, fr in frames: build(name, fr)
(out / 'build.json').write_text(json.dumps(report, indent=1) + '\n')
print(json.dumps(dict(fam=fam, line=report['ground_line'], frames=[(f['state'], f['opaque_px'], round(f['height_max'], 1)) for f in report['frames']])))
