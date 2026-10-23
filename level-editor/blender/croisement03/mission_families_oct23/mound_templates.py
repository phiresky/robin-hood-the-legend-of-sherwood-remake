#!/usr/bin/env python3
"""Make sprite-relative Croisement03 mound templates from the approved C02 flat-ground site-02 models.

initial: the retargeted site-02 model; every root node gets translation (-1332, 0, -231/sin35) so its local
         frame is the native display position (C02 site-02 display (1332, 231)); vertex/UV/index bytes unchanged.
applied: the C02 'scatter-site-02' ground receiver quad (same vertex/UV bytes, same material settings) with its
         texture replaced by the C03 last-transition frame (alpha from the approved C02 texture; masks identical).
"""
import io, json, math, sys, hashlib
from pathlib import Path
import numpy as np
from PIL import Image
sys.path.insert(0, str(Path(__file__).resolve().parent))
import glbio
S = math.sin(math.radians(35))
ANCHOR = (1332, 231)
T = [-float(ANCHOR[0]), 0.0, -ANCHOR[1] / S]
sha = lambda b: hashlib.sha256(b).hexdigest()
W = Path(__file__).resolve().parents[1]
LIB = Path('/home/phire/data/dev/2026/robin-hood-the-legend-of-sherwood/level-editor/library/mission-states/croisement02/reviewed-mounds-v1')
D = Path('/home/phire/data/dev/2026/robin-hood-the-legend-of-sherwood/datadirs/fullgame_gog_hackable/Data/Animations/Day')
out = W / 'mounds/candidate-v1'

# initial
src = out / 'initial-world-c02site02.glb'
doc, binc = glbio.load(src)
roots = doc['scenes'][0]['nodes']
for r in roots:
    n = doc['nodes'][r]
    assert not any(k in n for k in ('translation', 'rotation', 'scale', 'matrix', 'children'))
    n['translation'] = T
doc['scenes'] = [dict(name='c3-mound-initial', nodes=roots)]
glbio.write(out / 'initial.glb', doc, binc)

# applied scatter quad
sd, sb = glbio.load(LIB / 'scatter.glb')
scene = next(s for s in sd['scenes'] if s['name'] == 'scatter-site-02')
root = sd['nodes'][scene['nodes'][0]]
(kid,) = root['children']
node = sd['nodes'][kid]
prim = sd['meshes'][node['mesh']]['primitives'][0]
mat = sd['materials'][prim['material']]
tex = sd['textures'][mat['pbrMetallicRoughness']['baseColorTexture']['index']]
img = sd['images'][tex['source']]
c02tex = np.array(Image.open(io.BytesIO(glbio.view_bytes(sd, sb, img['bufferView']))).convert('RGBA'))
f2 = np.array(Image.open(D / 'Trapcr02.rhs.d/Croisement01 - hiding Pc/PatchTransition/14.png').convert('RGBA'))
f3 = np.array(Image.open(D / 'Trapcr03.rhs.d/Croisement01 - hiding Pc/PatchTransition/14.png').convert('RGBA'))
vis = c02tex[..., 3] > 0
assert ((c02tex[..., :3] == f2[..., :3]).all(-1) | ~vis).all(), 'C02 scatter texture is not the native frame'
new = c02tex.copy(); new[vis, :3] = f3[vis, :3]
buf = io.BytesIO(); Image.fromarray(new, 'RGBA').save(buf, 'PNG'); png = buf.getvalue()
views, blob = [], bytearray()
def add(data):
    while len(blob) % 4: blob.append(0)
    views.append(dict(buffer=0, byteOffset=len(blob), byteLength=len(data))); blob.extend(data); return len(views) - 1
acc = []
for key in ['POSITION', 'NORMAL', 'TEXCOORD_0']:
    a = sd['accessors'][prim['attributes'][key]]
    data = glbio.accessor(sd, sb, prim['attributes'][key])
    acc.append(dict({k: v for k, v in a.items() if k not in ('bufferView', 'byteOffset')}, bufferView=add(np.ascontiguousarray(data).tobytes())))
attrs = {k: i for i, k in enumerate(['POSITION', 'NORMAL', 'TEXCOORD_0'])}
pidx = None
if 'indices' in prim:
    a = sd['accessors'][prim['indices']]; data = glbio.accessor(sd, sb, prim['indices'])
    acc.append(dict({k: v for k, v in a.items() if k not in ('bufferView', 'byteOffset')}, bufferView=add(np.ascontiguousarray(data).tobytes()))); pidx = len(acc) - 1
iv = add(png)
newmat = dict(mat, name='c3-mound-scatter-receiver'); newmat['pbrMetallicRoughness'] = dict(mat['pbrMetallicRoughness'], baseColorTexture=dict(index=0))
p2 = dict(attributes=attrs, material=0, mode=prim.get('mode', 4)); 
if pidx is not None: p2['indices'] = pidx
ndoc = dict(asset=dict(version='2.0', generator='c3 mission-families-oct23-v1 mound_templates.py'), extensionsUsed=['KHR_materials_unlit'],
            scene=0, scenes=[dict(name='c3-mound-applied', nodes=[0])],
            nodes=[dict(name='Leaf receiver (C03 native last transition frame)', mesh=0, translation=T,
                        extras=dict(source_model=str(LIB / 'scatter.glb'), source_scene='scatter-site-02', source_receiver=node.get('extras', {}).get('physical_receiver')))],
            meshes=[dict(name='Leaf receiver', primitives=[p2])], materials=[newmat],
            textures=[dict(sampler=0, source=0)], samplers=sd['samplers'][tex.get('sampler', 0):tex.get('sampler', 0) + 1],
            images=[dict(name='c3-hiding-pc-transition-14', mimeType='image/png', bufferView=iv)],
            accessors=acc, bufferViews=views, buffers=[dict(byteLength=len(blob))])
glbio.write(out / 'applied.glb', ndoc, bytes(blob))
rep = dict(status='C03_MOUND_TEMPLATES_NOT_APPROVED', method=__doc__, anchor_c02_site02=ANCHOR, root_translation=T,
           initial=dict(path=str(out / 'initial.glb'), sha256=sha((out / 'initial.glb').read_bytes()), from_=str(src), from_sha256=sha(src.read_bytes()), root_nodes=len(roots)),
           applied=dict(path=str(out / 'applied.glb'), sha256=sha((out / 'applied.glb').read_bytes()), visible_texels=int(vis.sum()),
                        c02_texture_sha256=sha(glbio.view_bytes(sd, sb, img['bufferView'])), c03_frame=str(D / 'Trapcr03.rhs.d/Croisement01 - hiding Pc/PatchTransition/14.png')))
(out / 'templates.json').write_text(json.dumps(rep, indent=1) + '\n'); print(json.dumps(rep['initial']), json.dumps(rep['applied']))
