"""Bake only supported first hits into private approved master; render all20 saved views."""
import sys,json,hashlib,io
from pathlib import Path
import bpy,numpy as np
from PIL import Image
from mathutils import Matrix,Vector
from mathutils.bvhtree import BVHTree
from scipy.ndimage import distance_transform_edt
WT=Path(__file__).resolve().parents[4];sys.path.insert(0,str(WT/'level-editor/refinement'));from render_slots import acquire,release
sys.path.insert(0,str(Path(__file__).resolve().parent));from firsthit import Sampler
sys.path.insert(0,str(WT/'level-editor/blender/croisement03/bank_appearance_oct23_v1'));from bake_v2 import geometry
O=WT/'level-editor/work/active/croisement03/recovery-oct12-v1/bank052-rear-correction-oct25-v3';E=O/'experiment';OUT=O/'candidate';POOL=Path('/home/phire/data/dev/2026/robin-hood-the-legend-of-sherwood/level-editor/work/needs-review/lincoln-refinement/render-slots')
sha=lambda p:hashlib.sha256(Path(p).read_bytes()).hexdigest();arr=lambda p:np.array(Image.open(p).convert('RGBA'))
r=json.loads((O/'receiver-report.json').read_text());P=Path(r['master']);assert sha(P)==r['master_sha256'];assert json.loads((O/'restored/review.json').read_text())['protected_changes']==0;assert not OUT.exists()
acquire(directory=POOL)
try:
 OUT.mkdir();bpy.ops.wm.open_mainfile(filepath=str(P));o=bpy.context.scene.objects['Candidate bank 52'];before=geometry(o);assert before==r['geometry'];me=o.data;me.calc_loop_triangles();tree=BVHTree.FromPolygons([o.matrix_world@v.co for v in me.vertices],[tuple(t.vertices) for t in me.loop_triangles],all_triangles=True)
 z=np.load(O/'receiver-samples.npz');eligible=z['editable'];x,y,pos,faces=z['x'],z['y'],z['pos'],z['face'];norm=np.array([o.matrix_world.to_3x3().inverted().transposed()@p.normal for p in me.polygons]);norm/=np.maximum(np.linalg.norm(norm,axis=1),1e-12)[:,None]
 views=json.loads((E/'views.json').read_text())['views'];sampler=Sampler(views,arr(O/'restored/generated-restored.png'),arr(E/'mask.png'),arr(E/'solid.png'),tree)
 col,ok,vsrc=sampler.run(pos[eligible],norm[faces[eligible]]);sel=np.flatnonzero(eligible);filled=sel[ok]
 mat=next(s.material for s in o.material_slots if s.material.name.startswith('Inferred bank stone fill'));tex=next(n for n in mat.node_tree.nodes if n.type=='TEX_IMAGE');orig=tex.image;assert orig.packed_file
 original=arr(io.BytesIO(bytes(orig.packed_file.data)));out=original.copy();out[y[filled],x[filled],:3]=np.clip(np.round(col[ok]),0,255).astype('uint8')
 filledmask=np.zeros((1024,1024),bool);filledmask[y[filled],x[filled]]=True;covered=np.zeros_like(filledmask);covered[y,x]=True
 semantic=np.array(Image.open(O/'receiver-semantic-padded.png'))[:,:,0]>0;pad=semantic&~covered
 dist,(iy,ix)=distance_transform_edt(~filledmask,return_indices=True);pad&=dist<=3;out[pad,:3]=out[iy[pad],ix[pad],:3]
 guard=np.array(Image.open(O/'protected-game-camera-texels.png'))>0;assert not (filledmask&guard).any();assert np.array_equal(out[guard],original[guard]);assert np.array_equal(out[:,:,3],original[:,:,3]);assert not ((out!=original).any(2)&~(filledmask|pad)).any()
 Image.fromarray(out).save(OUT/'inferred-stone.png');prov=np.zeros((1024,1024),np.uint8);prov[y[eligible],x[eligible]]=60;prov[filledmask]=180;prov[pad]=240;Image.fromarray(prov).save(OUT/'provenance.png')
 new=bpy.data.images.load(str(OUT/'inferred-stone.png'),check_existing=False);new.name='Bank052 hidden stone approved-input v3 fill';new.colorspace_settings.name=orig.colorspace_settings.name;new.alpha_mode=orig.alpha_mode;new.pack();new.filepath='';tex.image=new;assert geometry(o)==before
 # All other materials, geometry, UVs, node topology and alpha remain untouched.
 model=OUT/'group-052.blend';bpy.ops.wm.save_as_mainfile(filepath=str(model));bpy.ops.object.select_all(action='DESELECT');o.select_set(True);bpy.context.view_layer.objects.active=o
 bpy.ops.export_scene.gltf(filepath=str(OUT/'group-052.glb'),export_format='GLB',use_selection=True,export_yup=True,export_texcoords=True,export_normals=True,export_materials='EXPORT',export_animations=False)
 report={'status':'BAKED_SAVED_MODEL_VISUAL_REVIEW_PENDING','geometry_unchanged':geometry(o)==before,'geometry':before,'master_before_sha256':sha(P),'master_after_sha256':sha(model),'glb_sha256':sha(OUT/'group-052.glb'),'eligible_texels':int(eligible.sum()),'supported_firsthit_filled':int(ok.sum()),'residual_retained_not_complete':int((~ok).sum()),'off_face_padding_only':int(pad.sum()),'protected_native_texel_changes':0,'physical_alpha_changes':0,'unsupported_sheet_pixels':sampler.rejected_support,'per_view_filled':sampler.view_counts,'rules':'Two-sided surface view scoring; exact first-hit geometry test0.08world units. Only supported editable pixels; no on-face mirror/nearest fallback. Nearest edge color used solely in off-face atlas gutters within3pixels.','residual_breakdown':'Compare frozen coverage and residual normal audit; residual retains prior texture and is not counted complete.'};(OUT/'bake-report.json').write_text(json.dumps(report,indent=2)+'\n')
 # Reopen the saved master for review, rather than rendering an unsaved memory state.
 bpy.ops.wm.open_mainfile(filepath=str(model));s=bpy.context.scene;o=s.objects['Candidate bank 52'];assert geometry(o)==before
 for ob in s.objects:
  if ob.type=='MESH':ob.hide_render=ob!=o
 s.render.engine='CYCLES';s.cycles.samples=16;s.cycles.seed=17;s.cycles.use_denoising=False;s.cycles.filter_width=.01;s.render.threads_mode='FIXED';s.render.threads=2;s.render.film_transparent=True;s.render.image_settings.file_format='PNG';s.render.image_settings.color_mode='RGBA';s.view_settings.view_transform='Standard';s.view_settings.look='None';s.render.resolution_x=s.render.resolution_y=384;s.render.resolution_percentage=100
 cd=bpy.data.cameras.new('Saved model review');cd.type='ORTHO';cd.clip_start=1;cd.clip_end=20000;cam=bpy.data.objects.new('Saved model review',cd);s.collection.objects.link(cam);s.camera=cam;V=OUT/'views';V.mkdir();records=[]
 for i,v in enumerate(views):
  cam.matrix_world=Matrix(v['camera_matrix_world']);cd.ortho_scale=v['ortho_scale'];bpy.context.view_layer.update();dst=V/f'after-{i}.png';s.render.filepath=str(dst);bpy.ops.render.render(write_still=True);records.append({'view':i,'file':str(dst),'sha256':sha(dst),'camera_matrix_world':v['camera_matrix_world'],'ortho_scale':v['ortho_scale']})
 assert sha(P)==r['master_sha256'];(OUT/'render-report.json').write_text(json.dumps({'status':'ALL20_SAVED_MODEL_VIEWS_RENDERED','saved_master_sha256':sha(model),'records':records},indent=2)+'\n');print(json.dumps(report))
finally:release()
