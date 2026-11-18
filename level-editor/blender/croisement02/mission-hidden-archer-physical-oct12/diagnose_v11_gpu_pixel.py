"""Trace the unchanged GPU mismatch pixel through each saved component."""
from pathlib import Path
import ast,io,json,sys,numpy as np
from PIL import Image
from build_retained_receiver_leaf_proof import load,arr,sha
from audit_retained_receiver_leaf_proof import image_bytes
from qualify import matrix
R=Path(__file__).resolve().parents[4];B=R/'level-editor/work/active/croisement02/connected-sprig-candidate-v11';p=Path(__file__).with_name('diagnose_sprig_owner_extra.py');tree=ast.parse(p.read_text());definition=next(n for n in tree.body if isinstance(n,ast.FunctionDef)and n.name=='trace');namespace=dict(np=np,arr=arr,image_bytes=image_bytes,matrix=matrix,Image=Image,io=io,sys=sys,r=np.deg2rad(35),cache={});exec(compile(ast.Module(body=[definition],type_ignores=[]),str(p),'exec'),namespace);trace=namespace['trace'];rows=[]
for frame in [0,3,4,5,10]:
 model=B/f'combined-source-context-v1/frame-{frame:02}.glb';d,b=load(model);row=dict(frame=frame,model_sha256=sha(model),point=[507.5,23.5],nodes=[])
 for node in range(6):
  depth,rgba,geom,ident=trace(d,b,[node],frame,np.array([[507.5,23.5]]));row['nodes'].append(dict(node=node,name=d['nodes'][node]['name'],depth=float(depth[0])if np.isfinite(depth[0])else None,rgba=rgba[0].tolist(),identity=ident[0].tolist(),geometry=bool(geom[0])))
 rows.append(row)
(B/'gpu-v3-single-pixel-cpu-hits.json').write_text(json.dumps(dict(status='CPU_COMPONENT_HITS_FOR_ACTUAL_GPU_MISMATCH',rows=rows),indent=2)+'\n');print(json.dumps(rows,indent=2))
