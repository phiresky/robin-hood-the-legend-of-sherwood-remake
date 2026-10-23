#!/usr/bin/env python3
"""Independent numpy z-buffer render of a saved GLB through the original game camera (1 unit = 1 native px).
Per glTF material: unlit -> baseColor texture; lit -> emissive texture (or baseColor); MASK -> baseColor alpha >= cutoff.
Nearest sampling at texel = floor(uv*size). Usage: soft_render.py model.glb x0 y0 w h out.png [tx ty tz] [--scene N] [--hide substr]"""
import sys, io, math, json
from pathlib import Path
import numpy as np
from PIL import Image
sys.path.insert(0, str(Path(__file__).resolve().parent))
import glbio
S, C = math.sin(math.radians(35)), math.cos(math.radians(35))


def render(path, rect, translate=(0, 0, 0), scene=None, hide=(), ss=1, buffers=None):
    doc, b = glbio.load(path)
    x0, y0, w, h = rect
    W, H = w * ss, h * ss
    col, dep = buffers if buffers is not None else (np.zeros((H, W, 4), np.uint8), np.full((H, W), -np.inf))
    imgs = {}
    def img(i):
        if i not in imgs:
            imgs[i] = np.array(Image.open(io.BytesIO(glbio.view_bytes(doc, b, doc['images'][doc['textures'][i]['source']]['bufferView']))).convert('RGBA'))
        return imgs[i]
    world = glbio.node_matrices(doc)
    nodes = range(len(doc['nodes']))
    if scene is not None:
        keep = set(); st = list(doc['scenes'][scene]['nodes'])
        while st:
            i = st.pop(); keep.add(i); st += doc['nodes'][i].get('children', [])
        nodes = sorted(keep)
    for ni in nodes:
        n = doc['nodes'][ni]
        if 'mesh' not in n or any(s in n.get('name', '') for s in hide):
            continue
        M = world[ni]
        for p in doc['meshes'][n['mesh']]['primitives']:
            g = doc['materials'][p['material']]; pb = g.get('pbrMetallicRoughness', {})
            unlit = 'KHR_materials_unlit' in g.get('extensions', {})
            cref = pb.get('baseColorTexture') if unlit or not g.get('emissiveTexture') else g['emissiveTexture']
            aref = pb.get('baseColorTexture') if g.get('alphaMode') in ('MASK', 'BLEND') else None
            pos = glbio.accessor(doc, b, p['attributes']['POSITION']).astype(float) @ M[:3, :3].T + M[:3, 3] + np.array(translate)
            idx = glbio.accessor(doc, b, p['indices']).astype(np.int64).reshape(-1, 3) if 'indices' in p else np.arange(len(pos)).reshape(-1, 3)
            uvc = glbio.accessor(doc, b, p['attributes'][f"TEXCOORD_{cref.get('texCoord', 0)}"]).astype(float) if cref else None
            uva = glbio.accessor(doc, b, p['attributes'][f"TEXCOORD_{aref.get('texCoord', 0)}"]).astype(float) if aref else None
            sx = (pos[:, 0] - x0) * ss; sy = (pos[:, 2] * S - pos[:, 1] * C - y0) * ss; dz = pos @ np.array([0, S, C])
            ci = img(cref['index']) if cref else None; ai = img(aref['index']) if aref else None
            fc = np.array([*(g.get('emissiveFactor') or pb.get('baseColorFactor', [1, 1, 1, 1]))[:3], 1]) * 255
            for t in idx:
                X, Y = sx[t], sy[t]
                bx0, by0 = max(int(np.floor(X.min())), 0), max(int(np.floor(Y.min())), 0)
                bx1, by1 = min(int(np.ceil(X.max())), W), min(int(np.ceil(Y.max())), H)
                if bx1 <= bx0 or by1 <= by0: continue
                xs, ys = np.meshgrid(np.arange(bx0, bx1) + .5, np.arange(by0, by1) + .5)
                den = (Y[1] - Y[2]) * (X[0] - X[2]) + (X[2] - X[1]) * (Y[0] - Y[2])
                if abs(den) < 1e-12: continue
                w0 = ((Y[1] - Y[2]) * (xs - X[2]) + (X[2] - X[1]) * (ys - Y[2])) / den
                w1 = ((Y[2] - Y[0]) * (xs - X[2]) + (X[0] - X[2]) * (ys - Y[2])) / den
                w2 = 1 - w0 - w1
                m = (w0 >= 0) & (w1 >= 0) & (w2 >= 0)
                if not m.any(): continue
                ww = np.stack([w0[m], w1[m], w2[m]], 1); px, py = (xs[m] - .5).astype(int), (ys[m] - .5).astype(int)
                z = ww @ dz[t]
                def samp(im, uv):
                    u = ww @ uv[t]; hh, wd = im.shape[:2]
                    tx = np.clip(np.floor(u[:, 0] * wd).astype(int), 0, wd - 1); ty = np.clip(np.floor(u[:, 1] * hh).astype(int), 0, hh - 1)
                    return im[ty, tx]
                c = samp(ci, uvc).astype(float) if ci is not None else np.tile(fc, (len(z), 1))
                ok = np.ones(len(z), bool)
                if ai is not None:
                    a = samp(ai, uva)[:, 3]
                    ok = a >= (g.get('alphaCutoff', .5) * 255 - 1e-3) if g.get('alphaMode') == 'MASK' else a > 0
                front = ok & (z > dep[py, px])
                dep[py[front], px[front]] = z[front]
                col[py[front], px[front], :3] = np.clip(c[front, :3], 0, 255).astype(np.uint8); col[py[front], px[front], 3] = 255
    return col


def render_many(items, rect, ss=1):
    x0, y0, w, h = rect
    buf = (np.zeros((h * ss, w * ss, 4), np.uint8), np.full((h * ss, w * ss), -np.inf))
    for it in items:
        render(it['path'], rect, it.get('translate', (0, 0, 0)), it.get('scene'), it.get('hide', ()), ss, buf)
    return buf[0]


if __name__ == '__main__':
    a = sys.argv[1:]
    scene = int(a[a.index('--scene') + 1]) if '--scene' in a else None
    hide = [a[i + 1] for i, x in enumerate(a) if x == '--hide']
    pos = [x for i, x in enumerate(a) if not x.startswith('--') and (i == 0 or a[i - 1] not in ('--scene', '--hide'))]
    rect = list(map(int, pos[1:5])); tr = list(map(float, pos[6:9])) if len(pos) >= 9 else (0, 0, 0)
    Image.fromarray(render(pos[0], rect, tr, scene, hide), 'RGBA').save(pos[5])
