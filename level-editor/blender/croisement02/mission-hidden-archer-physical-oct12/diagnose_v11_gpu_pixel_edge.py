"""Trace the unchanged GPU mismatch pixel through each saved component."""
from pathlib import Path
import ast,io,json,sys,numpy as np
from PIL import Image
from build_retained_receiver_leaf_proof import load,arr,sha
from audit_retained_receiver_leaf_proof import image_bytes
from qualify import matrix
R=Path(__file__).resolve().parents[4];B=R/'level-editor/work/active/croisement02/connected-sprig-candidate-v11';p=Path(__file__).with_name('diagnose_sprig_owner_extra.py');tree=ast.parse(p.read_text());definition=next(n for n in tree.body if isinstance(n,ast.FunctionDef)and n.name=='trace');namespace=dict(np=np,arr=arr,image_bytes=image_bytes,matrix=matrix,Image=Image,io=io,sys=sys,r=np.deg2rad(35),cache={});exec(compile(ast.Module(body=[definition],type_ignores=[]),str(p),'exec'),namespace);trace=namespace['trace'];rows=[]
for frame in [4,10]:
 model=B/f'combined-source-context-v1/frame-{frame:02}.glb';d,b=load(model);delta=np.linspace(-.01,.01,21);points=np.array([[507.5+x,23.5+y]for y in delta for x in delta]);row=dict(frame=frame,hits=[])
 for node in [0,2]:
  depth,rgba,geom,ident=trace(d,b,[node],frame,points)
  for i in np.flatnonzero(np.isfinite(depth)):
   row['hits'].append(dict(point=points[i].tolist(),node=node,depth=float(depth[i]),rgba=rgba[i].tolist(),identity=ident[i].tolist()))
 rows.append(row)
(B/'gpu-v3-single-pixel-edge-neighborhood.json').write_text(json.dumps(dict(status='SUBPIXEL_CPU_DIAGNOSTIC_NO_GEOMETRY_CHANGE',rows=rows),indent=2)+'\n');print([(r['frame'],len(r['hits']),r['hits'][:3])for r in rows])
