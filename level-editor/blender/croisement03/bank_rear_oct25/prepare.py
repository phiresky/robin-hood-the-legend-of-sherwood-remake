"""Freeze a rear-only bank052 receiver; no model or texture mutations."""
import sys,json,hashlib
from pathlib import Path
import bpy,numpy as np
from mathutils import Vector
from mathutils.bvhtree import BVHTree
from PIL import Image
from scipy.ndimage import binary_dilation
WT=Path(__file__).resolve().parents[4]
sys.path.insert(0,str(WT/'level-editor/blender/croisement03/bank_appearance_oct23_v1'))
from bake_v2 import raster,loop_tris,geometry
B=WT/'level-editor/work/active/croisement03/recovery-oct12-v1'
O=B/'bank052-rear-correction-oct25-v1';O.mkdir(exist_ok=True)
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
mask=np.zeros((1024,1024),bool);mask[y[rear],x[rear]]=True;mask&=~front
# Keep semantic border inside the selected texel set. No colour-threshold ownership.
Image.fromarray((mask*255).astype('uint8')).convert('RGB').save(O/'receiver-semantic.png')
Image.fromarray((front*255).astype('uint8')).save(O/'protected-game-camera-texels.png')
np.savez_compressed(O/'receiver-samples.npz',x=x,y=y,pos=pos,face=pi[t],visible=visible,rear=rear,editable=mask[y,x])
image=[n.image.name for n in o.material_slots[inferred[0]].material.node_tree.nodes if n.type=='TEX_IMAGE'][0]
spec={'targets':[{'name':'group-052-rear','blend':str(P),'blend_sha256':old,'object':o.name,'semantic':{image:str(O/'receiver-semantic.png')},'default':'black'}]}
(O/'render-spec.json').write_text(json.dumps(spec,indent=2)+'\n')
report={'status':'PREPARED_NOT_APPROVED_NO_GENERATION','master':str(P),'master_sha256':old,'geometry':geometry(o),'inferred_covered_texels':len(x),'game_camera_visible_inferred_texels':int(visible.sum()),'protected_visible_dilation_texels':int(front.sum()),'rear_eligible_texels':int(rear.sum()),'editable_texels':int(mask.sum()),'editable_game_camera_overlap':int((mask&front).sum()),'selection':'Inferred material only; face normal dot original camera direction < -0.15 and abs(world normal Z) <0.7. Protect all isolated-object first hits in original camera plus3 texel dilation. All exact-source material protected.','fallback':'No nearest or mirror propagation across unseen receiver. Bake only supported first-hit generation pixels. Residual remains previous texture and disclosed; if visible defect remains, prepare additional rear view input.','pins':{p.name:sha(p) for p in [O/'receiver-semantic.png',O/'protected-game-camera-texels.png',O/'receiver-samples.npz']}}
assert sha(P)==old and report['editable_game_camera_overlap']==0
(O/'receiver-report.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps(report))
