#!/usr/bin/env python3
"""Crossings03 hidden-archer leaf screens v3: a closed leaf cushion on the APPROVED vertical ground-line placement,
plus inferred end stakes.

 - Placement (approved, round 2): the screen stands vertically on the ground line fitted to the lower envelope of
   the initial frame. Optional per-column forward offset (archer04 only, see build.json): the line is moved toward
   the camera over the columns where it would cut through an installed neighbour, ramping smoothly back to the fit.
 - Front surface: every opaque native pixel is a quad whose corners map exactly onto the screen plane, so the game
   camera reproduces every native pixel. Pixels below the line lie on the ground in front.
 - Volume: each front corner has a back twin displaced straight away from the game camera by
   t = T_MAX * min(1, d / D)^0.5, where d is that corner's distance (px) to the nearest empty pixel of the frame's
   opaque mask (EDT; 0 on the silhouette and around inner gaps). Front and back share every silhouette vertex, so
   each leaf clump is a closed, rounded cushion (no extruded side walls, no stair steps). It is invisible in the game
   camera (same ray); its back texels are the front texels (inferred back).
 - End stakes: two vertical round stakes (radius 1.2, 12 sides) at the left and right ends, recessed 2 units behind
   the screen plane, from the ground up to the highest height whose game-camera projection stays inside the opaque
   mask of EVERY frame (the stakes persist through the drop). Wood colour: median of the darkest 10% of native screen
   pixels (inferred).
Usage: archer_cover_v3.py "<profile name>" out-dir [--forward x0,x1,px,ramp]
"""
import io, json, math, sys, hashlib
from pathlib import Path
import numpy as np
from PIL import Image
from scipy import ndimage
sys.path.insert(0, str(Path(__file__).resolve().parent)); import glbio
import os
S, C = math.sin(math.radians(35)), math.cos(math.radians(35)); T_MAX, D_PX, R_STAKE, RECESS = float(os.environ.get("C3_ARCHER_TMAX", "12")), 10.0, 1.2, 2.0
ACT = Path('/home/phire/data/dev/2026/robin-hood-the-legend-of-sherwood/level-editor/work/active/croisement03')
fam, out = sys.argv[1], Path(sys.argv[2]); out.mkdir(parents=True, exist_ok=False)
fwd = list(map(float, sys.argv[sys.argv.index('--forward') + 1].split(','))) if '--forward' in sys.argv else None
sha = lambda b: hashlib.sha256(b).hexdigest()
insts = json.load(open(ACT / 'state-scope.json'))['profile_families'][fam]; ref = insts[0]
px, py = ref['sprite']['position_x'], ref['sprite']['position_y']
frames = [('initial', ref['states']['initial']['frames'][0])] + [(f'transition-{i}', f) for i, f in enumerate(ref['states']['transition']['frames'])]
def keyed(path):
    a = np.array(Image.open(path).convert('RGBA')); r, g, b = a[..., 0].astype(int) >> 3, a[..., 1].astype(int) >> 2, a[..., 2].astype(int) >> 3
    op = (a[..., 3] >= 128) & (((r << 11) | (g << 5) | b) != 0x07C0); a = a.copy(); a[..., 3] = np.where(op, 255, 0); return a, op
a0, op0 = keyed(ACT / 'source-states' / frames[0][1]['image']); bx0, by0 = frames[0][1]['bbox'][:2]
cols = np.nonzero(op0.any(0))[0]; X = bx0 + cols + 0.5; Yb = np.array([by0 + np.nonzero(op0[:, c])[0].max() + 1.0 for c in cols])
keep = np.ones(len(X), bool)
for _ in range(8):
    k, m = np.polyfit(X[keep], Yb[keep], 1); keep = Yb - (k * X + m) >= -2.0
def offset(x):
    if not fwd: return 0.0
    x0, x1, d, ramp = fwd
    if x <= x1: return d
    return d * max(0.0, 1 - (x - x1) / ramp)
line = lambda x: k * x + m + offset(x)
def to3d(Xc, Yc):
    yb = line(Xc)
    hh, z = ((yb - Yc) / C, yb / S) if Yc <= yb else (0.0, Yc / S)
    return np.array([Xc - px, hh, z - py / S])
away = np.array([0, S, C])
# stakes: common opaque mask over all frames in screen space
masks = []
for _, fr in frames:
    _, op = keyed(ACT / 'source-states' / fr['image']); masks.append((fr['bbox'], op))
def covered(sx, sy):
    for (bx, by, w, h), op in masks:
        c, r = int(math.floor(sx - bx)), int(math.floor(sy - by))
        if not (0 <= c < w and 0 <= r < h and op[r, c]): return False
    return True
allx = sorted({bx + c for (bx, by, w, h), op in masks for c in np.nonzero(op.any(0))[0]})
stakes = []
for side, xs in (('left', allx[:12]), ('right', allx[::-1][:12])):
    best = None
    for xc in xs:
        xc = xc + 0.5; yb = line(xc); base_sy = yb - RECESS * S
        H = 0.0
        while True:  # stake axis + both silhouette edges must project inside every frame's mask
            hh = H + 0.5; sy = base_sy - hh * C
            if not all(covered(xc + dx, sy) for dx in (-R_STAKE, 0, R_STAKE)): break
            H = hh
            if H > 200: break
        base_ok = all(covered(xc + dx, base_sy - 0.25) for dx in (-R_STAKE, 0, R_STAKE))
        if base_ok and (best is None or H > best[1]): best = (xc, H)
    if best and best[1] >= 10: stakes.append(dict(side=side, x=best[0], height=best[1]))
dark = np.concatenate([keyed(ACT / 'source-states' / fr['image'])[0][keyed(ACT / 'source-states' / fr['image'])[1]][:, :3] for _, fr in frames])
lum = dark @ [0.299, 0.587, 0.114]; wood = np.median(dark[lum <= np.percentile(lum, 10)], 0)
report = dict(status='C03_ARCHER_COVER_V3_CANDIDATE_NOT_APPROVED', method=__doc__, family=fam, display_position=[px, py],
              ground_line=dict(slope=float(k), intercept=float(m), forward_offset=fwd), params=dict(T_MAX=T_MAX, D_PX=D_PX, stake_radius=R_STAKE, stake_recess=RECESS),
              stakes=stakes, stake_colour_srgb=[int(v) for v in wood], frames=[])
def build(name, fr):
    img, op = keyed(ACT / 'source-states' / fr['image']); bx, by, w, h = fr['bbox']
    dist = ndimage.distance_transform_edt(np.pad(op, 1))[1:-1, 1:-1]
    def cdist(cx, cy):  # corner (cx, cy) in local pixel corner coords: min over the 4 adjacent pixels (0 if any empty/outside)
        vals = []
        for yy in (cy - 1, cy):
            for xx in (cx - 1, cx):
                vals.append(dist[yy, xx] if 0 <= yy < h and 0 <= xx < w and op[yy, xx] else 0.0)
        return min(vals)
    vid, P, U, I = {}, [], [], []
    def v(cx, cy, back):
        key = (cx, cy, back)
        if key not in vid:
            p = to3d(bx + cx, by + cy)
            if back: p = p - T_MAX * min(1.0, cdist(cx, cy) / D_PX) ** 0.5 * away
            vid[key] = len(P); P.append(p); U.append((cx / w, cy / h))
        return vid[key]
    ys, xs = np.nonzero(op)
    for yy, xx in zip(ys, xs):
        # shared silhouette vertices: back corners with zero thickness are the front corners
        f = [v(xx, yy, 0), v(xx + 1, yy, 0), v(xx + 1, yy + 1, 0), v(xx, yy + 1, 0)]
        b = [v(cx, cy, 1) if cdist(cx, cy) > 0 else v(cx, cy, 0) for cx, cy in ((xx, yy), (xx + 1, yy), (xx + 1, yy + 1), (xx, yy + 1))]
        I += [f[0], f[1], f[2], f[0], f[2], f[3], b[0], b[2], b[1], b[0], b[3], b[2]]
    P = np.asarray(P, np.float32); U = np.asarray(U, np.float32); I = np.asarray(I, np.uint32)
    buf = io.BytesIO(); Image.fromarray(img, 'RGBA').save(buf, 'PNG'); png = buf.getvalue()
    # stakes mesh
    SP, SI = [], []
    for s in stakes:
        g = to3d(s['x'], line(s['x'])); g = np.array([g[0], 0.0, g[2] - RECESS])
        base = len(SP)
        for j in range(12):
            a = 2 * math.pi * j / 12; SP += [g + [R_STAKE * math.cos(a), -1.0, R_STAKE * math.sin(a)], g + [R_STAKE * math.cos(a), s['height'], R_STAKE * math.sin(a)]]
        for j in range(12):
            a0, a1 = base + 2 * j, base + 2 * ((j + 1) % 12); SI += [a0, a1, a1 + 1, a0, a1 + 1, a0 + 1]
        top = len(SP); SP.append(g + [0, s['height'], 0])
        for j in range(12): SI += [top, base + 2 * j + 1, base + 2 * ((j + 1) % 12) + 1]
    views, blob = [], bytearray()
    def add(data):
        while len(blob) % 4: blob.append(0)
        views.append(dict(buffer=0, byteOffset=len(blob), byteLength=len(data))); blob.extend(data); return len(views) - 1
    acc = [dict(bufferView=add(P.tobytes()), componentType=5126, count=len(P), type='VEC3', min=P.min(0).tolist(), max=P.max(0).tolist()),
           dict(bufferView=add(U.tobytes()), componentType=5126, count=len(U), type='VEC2'), dict(bufferView=add(I.tobytes()), componentType=5125, count=len(I), type='SCALAR')]
    iv = add(png)
    meshes = [dict(name='leaf screen', primitives=[dict(attributes=dict(POSITION=0, TEXCOORD_0=1), indices=2, material=0)])]
    nodes = [dict(name=f'{fam} {name} leaf screen', mesh=0, extras=dict(native_profile=fam, native_frame_sha256=fr['sha256'], state_role=name,
                  construction='native pixel quads on the approved vertical ground-line plane; closed rounded cushion displaced along the game-camera ray (inferred back)'))]
    lin = [float((c / 255) ** 2.2) for c in wood]
    mats = [dict(name=f'{fam} {name} exact native', doubleSided=True, alphaMode='MASK', alphaCutoff=0.5, extensions=dict(KHR_materials_unlit={}),
                 pbrMetallicRoughness=dict(baseColorTexture=dict(index=0), metallicFactor=0, roughnessFactor=1))]
    if SP:
        SP_ = np.asarray(SP, np.float32); SI_ = np.asarray(SI, np.uint32)
        acc += [dict(bufferView=add(SP_.tobytes()), componentType=5126, count=len(SP_), type='VEC3', min=SP_.min(0).tolist(), max=SP_.max(0).tolist()),
                dict(bufferView=add(SI_.tobytes()), componentType=5125, count=len(SI_), type='SCALAR')]
        mats.append(dict(name=f'{fam} end stakes (inferred wood)', doubleSided=True, extensions=dict(KHR_materials_unlit={}), pbrMetallicRoughness=dict(baseColorFactor=[*lin, 1.0], metallicFactor=0, roughnessFactor=1)))
        meshes.append(dict(name='end stakes', primitives=[dict(attributes=dict(POSITION=len(acc) - 2), indices=len(acc) - 1, material=1)]))
        nodes.append(dict(name=f'{fam} end stakes', mesh=1, extras=dict(inferred=True, stakes=stakes)))
    doc = dict(asset=dict(version='2.0', generator='c3 mission-families-oct23-v2 archer_cover_v3.py'), extensionsUsed=['KHR_materials_unlit'], scene=0,
               scenes=[dict(name=f'c3-{fam.split(" - ")[1].replace(" ", "-")}-{name}', nodes=list(range(len(nodes))))], nodes=nodes, meshes=meshes, materials=mats,
               textures=[dict(sampler=0, source=0)], samplers=[dict(magFilter=9728, minFilter=9728, wrapS=33071, wrapT=33071)],
               images=[dict(name=f'{name}-native', mimeType='image/png', bufferView=iv)], accessors=acc, bufferViews=views, buffers=[dict(byteLength=len(blob))])
    f = out / f'{name}.glb'; glbio.write(f, doc, bytes(blob))
    report['frames'].append(dict(state=name, native_frame=fr['image'], native_sha256=fr['sha256'], bbox=fr['bbox'], opaque_px=int(op.sum()), triangles=int(len(I) // 3) + len(SI) // 3,
                                 depth_max=float(T_MAX), model=str(f), model_sha256=sha(f.read_bytes()), render_rect_local=[bx - px, by - py, w, h]))
for name, fr in frames: build(name, fr)
(out / 'build.json').write_text(json.dumps(report, indent=1) + '\n')
print(json.dumps(dict(fam=fam, stakes=stakes, wood=report['stake_colour_srgb'], frames=[(f['state'], f['triangles']) for f in report['frames']])))
