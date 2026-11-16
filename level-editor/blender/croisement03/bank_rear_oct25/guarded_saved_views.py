"""Restore deterministic native guard in private master and render saved20views."""
import sys,json,hashlib
from pathlib import Path
import bpy
from mathutils import Matrix
WT=Path(__file__).resolve().parents[4];sys.path.insert(0,str(WT/'level-editor/refinement'));from render_slots import acquire,release
sys.path.insert(0,str(WT/'level-editor/blender/croisement03/bank_appearance_oct23_v1'));from bake_v2 import geometry
O=WT/'level-editor/work/active/croisement03/recovery-oct12-v1/bank052-rear-correction-oct25-v3';OUT=O/'candidate-v2';E=O/'experiment';P=Path(json.loads((O/'receiver-report.json').read_text())['master']);r=json.loads((O/'receiver-report.json').read_text());sha=lambda p:hashlib.sha256(Path(p).read_bytes()).hexdigest();POOL=Path('/home/phire/data/dev/2026/robin-hood-the-legend-of-sherwood/level-editor/work/needs-review/lincoln-refinement/render-slots')
acquire(directory=POOL)
try:
 bpy.ops.wm.open_mainfile(filepath=str(O/'candidate/group-052.blend'));o=bpy.context.scene.objects['Candidate bank 52'];before=geometry(o);assert before==r['geometry'];mat=next(s.material for s in o.material_slots if s.material.name.startswith('Inferred bank stone fill'));tex=next(n for n in mat.node_tree.nodes if n.type=='TEX_IMAGE');orig=tex.image;new=bpy.data.images.load(str(OUT/'inferred-stone.png'),check_existing=False);new.colorspace_settings.name=orig.colorspace_settings.name;new.alpha_mode=orig.alpha_mode;new.pack();new.filepath='';tex.image=new;model=OUT/'group-052.blend';bpy.ops.wm.save_as_mainfile(filepath=str(model));views=json.loads((E/'views.json').read_text())['views']
 # Reopen the saved master for review, rather than rendering an unsaved memory state.
 bpy.ops.wm.open_mainfile(filepath=str(model));s=bpy.context.scene;o=s.objects['Candidate bank 52'];assert geometry(o)==before
 for ob in s.objects:
  if ob.type=='MESH':ob.hide_render=ob!=o
 s.render.engine='CYCLES';s.cycles.samples=16;s.cycles.seed=17;s.cycles.use_denoising=False;s.cycles.filter_width=.01;s.render.threads_mode='FIXED';s.render.threads=2;s.render.film_transparent=True;s.render.image_settings.file_format='PNG';s.render.image_settings.color_mode='RGBA';s.view_settings.view_transform='Standard';s.view_settings.look='None';s.render.resolution_x=s.render.resolution_y=384;s.render.resolution_percentage=100
 cd=bpy.data.cameras.new('Saved model review');cd.type='ORTHO';cd.clip_start=1;cd.clip_end=20000;cam=bpy.data.objects.new('Saved model review',cd);s.collection.objects.link(cam);s.camera=cam;V=OUT/'views';V.mkdir();records=[]
 for i,v in enumerate(views):
  cam.matrix_world=Matrix(v['camera_matrix_world']);cd.ortho_scale=v['ortho_scale'];bpy.context.view_layer.update();dst=V/f'after-{i}.png';s.render.filepath=str(dst);bpy.ops.render.render(write_still=True);records.append({'view':i,'file':str(dst),'sha256':sha(dst),'camera_matrix_world':v['camera_matrix_world'],'ortho_scale':v['ortho_scale']})
 assert sha(P)==r['master_sha256'];(OUT/'render-report.json').write_text(json.dumps({'status':'ALL20_SAVED_MODEL_VIEWS_RENDERED','saved_master_sha256':sha(model),'records':records},indent=2)+'\n');print('saved20views complete')
finally:release()
