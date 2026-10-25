"""Audit lower-angle first hits and prepare supplementary camera specification."""
import sys,json,math
from pathlib import Path
import bpy,numpy as np
from mathutils import Vector
from mathutils.bvhtree import BVHTree
WT=Path(__file__).resolve().parents[4];O=WT/'level-editor/work/active/croisement03/recovery-oct12-v1/bank052-rear-correction-oct25-v3'
spec=json.loads((O/'render-spec.json').read_text());t=spec['targets'][0];bpy.ops.wm.open_mainfile(filepath=t['blend']);o=bpy.context.scene.objects[t['object']];me=o.data;me.calc_loop_triangles();tree=BVHTree.FromPolygons([o.matrix_world@v.co for v in me.vertices],[tuple(t.vertices) for t in me.loop_triangles],all_triangles=True)
z=np.load(O/'receiver-samples.npz');q=np.load(O/'direct-hit-coverage.npz');p=z['pos'];eligible=q['editable'];old=q['direct'];covered=old.copy();hits=[];dirs=[]
norm=np.array([o.matrix_world.to_3x3().inverted().transposed()@f.normal for f in me.polygons]);norm/=np.maximum(np.linalg.norm(norm,axis=1),1e-12)[:,None];ns=norm[z['face']]
directions=[[math.cos(math.radians(i*45))*math.cos(math.radians(-20)),math.sin(math.radians(i*45))*math.cos(math.radians(-20)),math.sin(math.radians(-20))] for i in range(8)]+[[0,1,0],[1,0,0],[0,0,-1],[0,0.5,-0.8660254037844386]]
for direction in directions:
 d=np.array(direction,dtype=float);d/=np.linalg.norm(d);dirs.append(d.tolist());hset=np.zeros(len(p),bool)
 for j in np.flatnonzero(eligible):
  h=tree.ray_cast(Vector(p[j]+d*3000),Vector(-d),6000)[0];hset[j]=h is not None and np.linalg.norm(np.array(h)-p[j])<.08
 hits.append(hset);covered|=hset
residual=eligible&~covered
report={'standard8_direct':int((eligible&old).sum()),'supplement_direct_by_view':[int((eligible&h).sum()) for h in hits],'newly_direct_with_supplement':int((eligible&covered&~old).sum()),'remaining_unseen':int(residual.sum()),'remaining_downward':int((residual&(ns[:,2]<-.5)).sum()),'remaining_upward':int((residual&(ns[:,2]>.5)).sum()),'remaining_sideward':int((residual&(abs(ns[:,2])<=.5)).sum()),'remaining_at_ground_z_le_0_1':int((residual&(p[:,2]<=.1)).sum()),'residual_status':'Not appearance complete. Remaining hidden samples require inspection for enclosed interior/ground-contact vs exposed narrow cavities before completion.'}
np.savez_compressed(O/'supplement-direct-hit.npz',x=z['x'],y=z['y'],eligible=eligible,original_direct=old,supplement_hits=np.array(hits),remaining=residual,normals=ns)
(O/'supplement-coverage.json').write_text(json.dumps(report,indent=2)+'\n');t['directions']=dirs;t['name']='group-052-rear-lower';(O/'supplement-spec.json').write_text(json.dumps(spec,indent=2)+'\n');print(json.dumps(report))
