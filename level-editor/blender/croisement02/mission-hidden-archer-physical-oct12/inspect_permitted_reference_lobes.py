"""Inspect the two authorized tree exemplars without modifying their models."""
from pathlib import Path
import json
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from mpl_toolkits.mplot3d.art3d import Poly3DCollection
from build_retained_receiver_leaf_proof import load, arr, sha
from qualify import matrix
ROOT=Path(__file__).resolve().parents[4]
BASE=ROOT/'level-editor/work/active/croisement02/permitted-reference-transfer-oct13-v1'
OUT=BASE/'structural-inspection-v1';OUT.mkdir(exist_ok=False)
rows=[]
fig=plt.figure(figsize=(14,8))
for row,name in enumerate(['leicester-southeast-cottage-tree','leicester-moat-bank-tree']):
 path=BASE/'models'/name/'model.glb';doc,raw=load(path)
 crown=next(n for n in doc['nodes'] if 'crown' in n.get('name','').lower())
 primitives=doc['meshes'][crown['mesh']]['primitives'];parts=[];metrics=[]
 for p in primitives:
  material=doc['materials'][p['material']];label=material.get('name','')
  if 'lobe00' not in label:continue
  xyz=arr(doc,raw,p['attributes']['POSITION']);xyz=(np.c_[xyz,np.ones(len(xyz))]@matrix(crown).T)[:,:3]
  faces=arr(doc,raw,p['indices']).reshape(-1,3);parts.append((xyz,faces,label))
  metrics.append(dict(material=label,vertices=len(xyz),triangles=len(faces),alpha_mode=material.get('alphaMode','OPAQUE'),double_sided=material.get('doubleSided',False),bounds=[xyz.min(0).tolist(),xyz.max(0).tolist()]))
 vertices=np.concatenate([p[0]for p in parts]);center=vertices.mean(0);span=np.ptp(vertices,axis=0)
 for col,(elev,azim,title)in enumerate([(20,-55,'oblique'),(0,0,'side'),(85,-90,'above')]):
  ax=fig.add_subplot(2,3,row*3+col+1,projection='3d')
  for xyz,faces,label in parts:
   color='#668b55'if ' source.'in label else('#adadad'if 'unknown'in label else'#886341')
   ax.add_collection3d(Poly3DCollection((xyz-center)[faces],facecolors=color,edgecolors='#333333',linewidths=.15))
  for setter,i in[(ax.set_xlim,0),(ax.set_ylim,1),(ax.set_zlim,2)]:setter(-span[i]/2,span[i]/2)
  ax.set_box_aspect(span.copy());ax.view_init(elev,azim);ax.set_title(name.replace('leicester-','')+' / '+title,fontsize=9)
 rows.append(dict(name=name,path=str(path.relative_to(ROOT)),sha256=sha(path),lobe00_parts=metrics,lobe00_extent=span.tolist(),crown_primitives=len(primitives)))
fig.tight_layout();fig.savefig(OUT/'reference-lobe-solid.jpg',dpi=130);plt.close(fig)
report=dict(scope='Only the two user-permitted trees, unmodified geometry. Solid diagram ignores material alpha and is not a rendered appearance review.',references=rows,findings=['Both trees use eight foliage lobes with separately assigned source, inferred rear and transverse material surfaces.','Fine foliage detail is principally supplied by alpha-masked texture; the models do not provide evidence for individually shaped smooth bulbous leaves.','These are form references, not proof that any new candidate may omit a closed physical body or source fidelity.','User criticism of insufficient tree depth remains applicable; existing reference depth is not a target to copy.'])
(OUT/'report.json').write_text(json.dumps(report,indent=2)+'\n');print(OUT)
