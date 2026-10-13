"""Attribute measured inherited GPU residuals to exact retained primitives."""
from pathlib import Path
import ast, copy, io, json, sys
import numpy as np
from PIL import Image
from build_retained_receiver_leaf_proof import load, arr, sha
from audit_retained_receiver_leaf_proof import image_bytes
from qualify import matrix
ROOT=Path(__file__).resolve().parents[4]
BASE=ROOT/'level-editor/work/active/croisement02/profile01-current-input-v1/contact-candidate-v5'
recipe=Path(__file__).with_name('audit_sprig_full_scene_first_hit.py')
fn=next(n for n in ast.parse(recipe.read_text()).body if isinstance(n,ast.FunctionDef)and n.name=='trace')
exec(compile(ast.Module(body=[fn],type_ignores=[]),str(recipe),'exec'))
r=np.deg2rad(35);cache={};sys.argv.append('--respect-sidedness')
runtime=BASE/'extraction-browser-v1/captures/runtime.json'
result=json.loads(runtime.read_text())
witnesses=result['results'][0]['witnesses']
points=np.array([[w['x']+.5,w['y']+.5]for w in witnesses])
path=BASE/'temporal-v1/frame-00.glb';doc,binary=load(path)
depth=np.full(len(points),-np.inf);rows=[dict(x=w['x'],y=w['y'],gpu_rgba=w['full'])for w in witnesses]
for ni,node in enumerate(doc['nodes']):
 if 'mesh' not in node:continue
 for pi,primitive in enumerate(doc['meshes'][node['mesh']]['primitives']):
  local=copy.deepcopy(doc);local['meshes'][node['mesh']]['primitives']=[primitive]
  z,color,_=trace(local,binary,[ni],0,points)
  for i in np.flatnonzero(z>depth):
   depth[i]=z[i];rows[i].update(node=ni,primitive=pi,material=doc['materials'][primitive['material']]['name'],cpu_rgba=color[i].tolist())
for row in rows:row['max_rgba_difference']=int(np.abs(np.array(row['cpu_rgba'],int)-np.array(row['gpu_rgba'],int)).max())
counts={}
for row in rows:
 key=f"node{row['node']}/primitive{row['primitive']}/{row['material']}";counts[key]=counts.get(key,0)+1
out=BASE/'extraction-browser-v1/root-review-input-v1/static-residual-attribution.json'
out.write_text(json.dumps(dict(status='ACTUAL_GPU_RESIDUAL_LOCATIONS_CLASSIFIED_WITH_CPU_PRIMITIVE_WINNERS',runtime_sha256=sha(runtime),model_sha256=sha(path),counts=counts,rows=rows,limits=['Attribution explains source of discrepancy; does not waive nativecolor mismatch.','Primitive winner confirmation is initialpose; residual pixelpositions are identical across14actualposes.','No model or material modified.']),indent=2)+'\n')
print(counts);print('max CPU/GPU channel difference',max(row['max_rgba_difference']for row in rows))
