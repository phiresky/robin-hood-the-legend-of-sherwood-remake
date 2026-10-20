"""Reopen the repaired model and freeze exact source/geometry/provenance checks."""
from pathlib import Path
import sys,json,hashlib
import numpy as np
R=Path.cwd();sys.path.insert(0,str(R/'level-editor/refinement'));import bpy
from render_slots import acquire,release
D=R/'level-editor/work/active/croisement02/log-trap-completion-oct13-v1';B=D/'approved-v46-texture-baked-oct20-v3';O=D/'approved-v46-texture-baked-oct20-v4';sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
def state():
 result={}
 for obj in bpy.data.objects:
  if obj.type!='MESH':continue
  m=next((m for m in obj.data.materials if m and m.get('source_ownership_bake')),None)
  if m is None:continue
  im=next(n.image for n in m.node_tree.nodes if n.type=='TEX_IMAGE');w,h=im.size;a=np.empty(w*h*4,np.float32);im.pixels.foreach_get(a)
  result[obj.name]={'rgba':a.reshape(h,w,4),'geometry':[[v.co[:] for v in obj.data.vertices],[list(p.vertices) for p in obj.data.polygons],[list(r) for r in obj.matrix_world]],'uv':[list(x.uv) for x in obj.data.uv_layers.active.data]}
 return result
acquire(directory=Path('/home/phire/data/dev/2026/robin-hood-the-legend-of-sherwood/level-editor/work/needs-review/lincoln-refinement/render-slots'))
try:
 bpy.ops.wm.open_mainfile(filepath=str(B/'model.blend'));old=state();bpy.ops.wm.open_mainfile(filepath=str(O/'model.blend'));new=state();assert old.keys()==new.keys();rows=[];(O/'provenance').mkdir(exist_ok=True)
 for row in json.loads((B/'report.json').read_text())['layers'][0]['objects']:
  name=row['object'];a=old[name];b=new[name];p=np.load(row['texel_provenance']['path'])['ownership'];assert a['geometry']==b['geometry'];assert a['uv']==b['uv'];assert np.array_equal(a['rgba'][p==1],b['rgba'][p==1]);assert np.array_equal(a['rgba'][:,:,3],b['rgba'][:,:,3]);changed=np.any(a['rgba']!=b['rgba'],axis=2);q=p.copy();q[changed]=3;out=O/'provenance'/Path(row['texel_provenance']['path']).name;np.savez_compressed(out,ownership=q,changed=changed)
  rows.append({'object':name,'changed_texels':int(changed.sum()),'protected_texels':int(np.count_nonzero(p==1)),'source_changes':0,'provenance_path':str(out),'provenance_sha256':sha(out)})
 (O/'verification.json').write_text(json.dumps({'status':'REOPENED_SOURCE_RGBA_ALPHA_GEOMETRY_UV_EXACT','model_sha256':sha(O/'model.blend'),'baseline_sha256':sha(B/'model.blend'),'objects':rows,'protected_texels':sum(r['protected_texels'] for r in rows),'actual_changed_texels':sum(r['changed_texels'] for r in rows)},indent=2)+'\n')
finally:release()
