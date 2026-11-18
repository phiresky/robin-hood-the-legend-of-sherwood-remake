"""Independently compare saved endpoint geometry and UVs to its frozen source."""
from pathlib import Path
import json,hashlib
import bpy
import numpy as np
from scipy.spatial import cKDTree
D=Path('level-editor/work/active/croisement02/log-trap-completion-oct13-v1');O=D/'eighteen-endpoint-review-oct20-v1';M=np.array([[1,0,0],[0,0,-1],[0,1,0]])
end=json.loads((D/'eighteen-terminal-ray-supported-oct20-v2/fit.json').read_text());orig=json.loads((D/'source-short-blunt-left-end-v46/fit.json').read_text())
def snapshot():
 r=[]
 for i in range(18):
  o=bpy.data.objects[f'Source-sized static log {i:02d}'];r.append({'local':np.array([v.co[:]for v in o.data.vertices]),'uv':np.array([u.uv[:]for u in o.data.uv_layers.active.data]),'world':np.array([o.matrix_world@v.co for v in o.data.vertices]),'materials':[m.name for m in o.data.materials]})
 return r
bpy.ops.wm.open_mainfile(filepath=str((D/'approved-v46-texture-baked-oct20-v4/model.blend').resolve()));before=snapshot();bpy.ops.wm.open_mainfile(filepath=str((O/'model.blend').resolve()));after=snapshot();checks=[]
for i,(a,b,p) in enumerate(zip(before,after,end['poses'])):
 expected=((np.array(orig['custom_vertices'][i])-p['source_center'])@np.array(p['rotation']).T+p['center'])@M.T
 err=float(cKDTree(expected).query(b['world'])[0].max());assert err<.001,(i,err)
 for key in ['local','uv']:assert np.array_equal(a[key],b[key]),(i,key)
 assert a['materials']==b['materials'];checks.append({'piece':i,'world_vertex_error':err,'local_vertices_uv_material_names_exact':True})
(O/'saved-pose-audit.json').write_text(json.dumps({'model_sha256':hashlib.sha256((O/'model.blend').read_bytes()).hexdigest(),'checks':checks},indent=2)+'\n')
