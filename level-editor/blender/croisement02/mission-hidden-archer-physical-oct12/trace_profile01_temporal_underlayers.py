"""Attribute every original depth layer exposed by temporal contact witnesses."""
from pathlib import Path
import ast,sys,io,json
import numpy as np
from PIL import Image
from build_retained_receiver_leaf_proof import load,arr,sha
from audit_retained_receiver_leaf_proof import image_bytes
from qualify import matrix
ROOT=Path(__file__).resolve().parents[4];B=ROOT/'level-editor/work/active/croisement02/profile01-current-input-v1';OUT=B/'contact-surface-identity-v1/temporal-underlayers.json';assert not OUT.exists();d,b=load(B/'source-role-components-v1/tree00-source-components.glb');report=json.loads((B/'contact-candidate-v4/temporal-v1/cpu-v1/report.json').read_text());recipe=Path(__file__).with_name('audit_sprig_full_scene_first_hit.py');fn=next(n for n in ast.parse(recipe.read_text()).body if isinstance(n,ast.FunctionDef)and n.name=='trace');code=ast.unparse(fn).replace("for p in d['meshes'][node['mesh']]['primitives']:","for primitive_index,p in enumerate(d['meshes'][node['mesh']]['primitives']):");needle='ok = (rgba[:, 3] / 255 > cut) & (dist > depth[pi])';assert needle in code;code=code.replace(needle,"all_hits.extend(dict(point=point.tolist(),primitive=primitive_index,triangle=int(use[k]),rgba=rgba[k].tolist(),texture_pixel=xy[k].tolist(),depth=float(dist[k]))for k in np.flatnonzero(rgba[:,3]/255>cut));"+needle);exec(code);r=np.deg2rad(35);cache={};sys.argv.append('--respect-sidedness')
context=ROOT/'level-editor/work/active/croisement02/full-parent-attachment-context-v1';native=np.array(Image.open(context/'native-frame-00.png').convert('RGBA'));rgb=native[:,:,:3].astype(np.uint16);key=((rgb[:,:,0]>>3)<<11)|((rgb[:,:,1]>>2)<<5)|(rgb[:,:,2]>>3);native[:,:,3]=((key!=0x7c0)&(key!=31))*255;background=np.array(Image.open(ROOT/'level-editor/library/mission-states/croisement02/resources/df7939d17d06ef4a9a930aeefafb8c9571b9bfc5dd982c2b39f4c04b0e2b58d2.png').convert('RGBA'));rows=[];selected=set()
for row in report['rows']:
 points=np.array(row['crown_extra_native_visible_positions']);all_hits=[]
 if len(points):trace(d,b,[0],row['frame'],points)
 for hit in all_hits:
  if hit['primitive']!=0:hit['source_identity']='UNPROVEN_OTHER_MATERIAL';continue
  x,y=hit['texture_pixel'];is_owner=0<=y<native.shape[0]and 0<=x<native.shape[1]and native[y,x,3]>0;expected=native[y,x]if is_owner else background[y,x+140];hit['original_independent_rgba']=expected.tolist();hit['source_identity']='native-moving-source'if is_owner else'native-static-background';hit['exact_independent_match']=hit['rgba']==expected.tolist();assert hit['exact_independent_match'];selected.add(hit['triangle'])
 rows.append(dict(frame=row['frame'],hits=all_hits))
OUT.write_text(json.dumps(dict(status='ALL_TEMPORAL_EXPOSED_FRONT_LAYERS_INDEPENDENTLY_ATTRIBUTED',source_model_sha256=sha(B/'source-role-components-v1/tree00-source-components.glb'),front_triangles=sorted(selected),rows=rows,limits=['Source identity comes from the exact original atlas/native/background correspondence, not a candidate-derived pixel mask.','Selected surfaces can contain both native moving and background texels; both remain represented by new source/receiver bodies.','No source alpha or original model modified by this trace.']),indent=2)+'\n');print('Original front surfaces',sorted(selected))
