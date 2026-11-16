"""Freeze a rear-only bank052 receiver; no model or texture mutations."""
import sys,json,hashlib
from pathlib import Path
import bpy,numpy as np
from mathutils import Vector
from mathutils.bvhtree import BVHTree
from PIL import Image
from scipy.ndimage import binary_dilation
from scipy.spatial import cKDTree
WT=Path(__file__).resolve().parents[4]
sys.path.insert(0,str(WT/'level-editor/blender/croisement03/bank_appearance_oct23_v1'))
from bake_v2 import raster,loop_tris,geometry
B=WT/'level-editor/work/active/croisement03/recovery-oct12-v1'
O=B/'bank052-rear-correction-oct25-v3';O.mkdir(exist_ok=True)
P=B/'bank-appearance-oct23-v1/candidates-v2/group-052.blend'
sha=lambda p:hashlib.sha256(Path(p).read_bytes()).hexdigest()
old=sha(P);bpy.ops.wm.open_mainfile(filepath=str(P));o=bpy.context.scene.objects['Candidate bank 52'];me=o.data
inferred=[i for i,s in enumerate(o.material_slots) if s.material.name.startswith('Inferred bank stone fill')];assert len(inferred)==1
faces=[p.index for p in me.polygons if p.material_index==inferred[0]]
uv,co,pi=loop_tris(o,'Inferred surface unwrap',faces)
t,x,y,b=raster(uv,1024,1024);pos=np.einsum('nk,nkc->nc',b,co[t])
normal=np.array([o.matrix_world.to_3x3().inverted().transposed()@p.normal for p in me.polygons]);normal/=np.maximum(np.linalg.norm(normal,axis=1),1e-12)[:,None]
d=np.array(bpy.context.scene.objects['Bank view0'].matrix_world.to_3x3()@Vector((0,0,1)));d/=np.linalg.norm(d)
me.calc_loop_triangles();tree=BVHTree.FromPolygons([o.matrix_world@v.co for v in me.vertices],[tuple(t.vertices) for t in me.loop_triangles],all_triangles=True)
visible=[]
for p in pos:
 h=tree.ray_cast(Vector(p+d*3000),Vector(-d),6000)[0]
 visible.append(h is not None and np.linalg.norm(np.array(h)-p)<0.08)
visible=np.array(visible);front=np.zeros((1024,1024),bool);front[y[visible],x[visible]]=True
front=binary_dilation(front,iterations=3)
rear=(normal[pi[t]]@d<-.15)&(np.abs(normal[pi[t],2])<.7)
# Rear wall microfacets can point sideways/up; original-camera ownership, not
# the local normal, is the hard protection boundary. Extend across nearby relief
# bands on the same inferred stone surface. No exact-material samples exist here.
oldmask=np.zeros((1024,1024),bool);oldmask[y[rear],x[rear]]=True;oldmask&=~front
seed=oldmask[y,x]
distance,_=cKDTree(pos[seed]).query(pos)
expand=~front[y,x]
mask=np.zeros((1024,1024),bool);mask[y[expand],x[expand]]=True
old_view=json.loads((B/'bank052-rear-correction-oct25-v1/renders/renders.json').read_text())
direct=np.zeros(len(pos),bool);view_direct=[]
for i in range(8):
 rec=next(r for r in old_view['records'] if r['view']==i and r['mode']=='textured')
 from mathutils import Matrix
 cm=Matrix(rec['camera_matrix_world']);direction=np.array(cm.to_3x3()@Vector((0,0,1)));direction/=np.linalg.norm(direction)
 hits=np.zeros(len(pos),bool)
 for j in np.flatnonzero(expand):
  p=pos[j];h=tree.ray_cast(Vector(p+direction*3000),Vector(-direction),6000)[0]
  hits[j]=h is not None and np.linalg.norm(np.array(h)-p)<.08
 direct|=hits;view_direct.append(int(hits.sum()))
np.savez_compressed(O/'direct-hit-coverage.npz',x=x,y=y,editable=expand,direct=direct)
added=expand&~seed
trace={'previous_editable':int(seed.sum()),'added_hidden_inferred_texels':int(added.sum()),'scope':'All inferred surfaces except original-camera guard; includes exposed underside','added_original_camera_visible':int((added&visible).sum()),'added_disallowed_by_rear_normal':int((added&~rear).sum()),'directly_seen_by_eight_cameras':int((expand&direct).sum()),'not_directly_seen':int((expand&~direct).sum()),'direct_by_view':view_direct,'legitimate_observed_detail_guard':'All source exact material excluded; any inferred surface visible from original camera protected with3texel dilation. Added strips are hidden inferred faces, not observed original detail. Existing normal-only classification split contiguous sculpted wall relief.'}
(O/'coverage-trace.json').write_text(json.dumps(trace,indent=2)+'\n')
# Keep semantic border inside the selected texel set. No colour-threshold ownership.
Image.fromarray((mask*255).astype('uint8')).convert('RGB').save(O/'receiver-semantic.png')
Image.fromarray((front*255).astype('uint8')).save(O/'protected-game-camera-texels.png')
np.savez_compressed(O/'receiver-samples.npz',x=x,y=y,pos=pos,face=pi[t],visible=visible,rear=rear,editable=mask[y,x])
image=[n.image.name for n in o.material_slots[inferred[0]].material.node_tree.nodes if n.type=='TEX_IMAGE'][0]
spec={'targets':[{'name':'group-052-rear','blend':str(P),'blend_sha256':old,'object':o.name,'semantic':{image:str(O/'receiver-semantic.png')},'default':'black'}]}
(O/'render-spec.json').write_text(json.dumps(spec,indent=2)+'\n')
report={'status':'PREPARED_NOT_APPROVED_NO_GENERATION','master':str(P),'master_sha256':old,'geometry':geometry(o),'inferred_covered_texels':len(x),'game_camera_visible_inferred_texels':int(visible.sum()),'protected_visible_dilation_texels':int(front.sum()),'rear_eligible_texels':int(rear.sum()),'editable_texels':int(mask.sum()),'editable_game_camera_overlap':int((mask&front).sum()),'selection':'All hidden inferred surfaces including underside, irrespective of face normal/distance. Full original-camera first hits plus3texel dilation and all exact-source material protected.','fallback':'No nearest or mirror propagation across unseen receiver. Bake only supported first-hit generation pixels. Residual remains previous texture and disclosed; if visible defect remains, prepare additional rear view input.','pins':{p.name:sha(p) for p in [O/'receiver-semantic.png',O/'protected-game-camera-texels.png',O/'receiver-samples.npz']}}
assert sha(P)==old and report['editable_game_camera_overlap']==0
(O/'receiver-report.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps(report))
