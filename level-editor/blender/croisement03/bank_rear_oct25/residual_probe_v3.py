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
z2=np.load(O/'supplement-direct-hit.npz');res=z2['remaining'];visible_normal=np.zeros(len(p),bool);nearest_error=[]
for j in np.flatnonzero(res):
 d=ns[j];h=tree.ray_cast(Vector(p[j]+d*3000),Vector(-d),6000)[0]
 err=np.linalg.norm(np.array(h)-p[j]) if h is not None else 99999
 nearest_error.append(err);visible_normal[j]=err<.08
report={'remaining_samples':int(res.sum()),'visible_from_own_face_normal':int(visible_normal.sum()),'not_firsthit_along_own_normal':int((res&~visible_normal).sum()),'hit_distance_quantiles':np.percentile(nearest_error,[0,10,50,90,100]).tolist(),'note':'Not first-hit along own normal is occlusion evidence, not proof of internal enclosure.'}
(O/'residual-normal-probe.json').write_text(json.dumps(report,indent=2)+'\n');np.savez_compressed(O/'residual-normal-probe.npz',visible=visible_normal);print(json.dumps(report))
