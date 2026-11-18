"""Reopen and review shared cart assembly; report bounded contact claims explicitly."""
import argparse,json,hashlib,sys,math
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3];sys.path.insert(0,str(ROOT/'level-editor/refinement'))
from render_slots import acquire,release

def main():
 p=argparse.ArgumentParser();p.add_argument('--pool',required=True);a=p.parse_args(sys.argv[sys.argv.index('--')+1:]);base=ROOT/'level-editor/work/active/croisement02/cart-motion-completion-oct13-v1/north-cart/shared-front-assembly-v3-supports';out=base/'saved-review-v1';out.mkdir(exist_ok=False);m=json.loads((base/'manifest.json').read_text());assert hashlib.sha256((base/'candidate.blend').read_bytes()).hexdigest()==m['model_sha256'];acquire(directory=a.pool)
 try:
  import bpy,numpy as np
  from PIL import Image
  from mathutils import Vector
  bpy.ops.wm.open_mainfile(filepath=str(base/'candidate.blend'));scene=bpy.context.scene;objects=[o for o in scene.objects if o.type=='MESH'];bounds={o.name:np.array([list(o.matrix_world@v.co)for v in o.data.vertices])for o in objects};allv=np.concatenate(list(bounds.values()));low=allv.min(0);high=allv.max(0);center=Vector((low+high)/2);scene.camera.data.type='ORTHO';scene.camera.data.ortho_scale=float(np.linalg.norm(high-low)*1.15);scene.camera.data.clip_end=10000;scene.render.resolution_x=scene.render.resolution_y=256;scene.render.resolution_percentage=100;scene.render.film_transparent=True;gray=bpy.data.materials.new('Review solid');gray.use_nodes=True;gray.node_tree.nodes['Principled BSDF'].inputs['Base Color'].default_value=(.17,.17,.17,1);sheets={k:Image.new('RGB',(1024,512),'#122337')for k in ['textured','solid']};cameras=[]
  for i in range(8):
   angle=i*math.tau/8;direction=Vector((math.sin(angle)*math.cos(math.radians(35)),-math.cos(angle)*math.cos(math.radians(35)),math.sin(math.radians(35))));scene.camera.location=center+direction*1000;scene.camera.rotation_euler=(center-scene.camera.location).to_track_quat('-Z','Y').to_euler();bpy.context.view_layer.update();cameras.append(dict(index=i,matrix_world=[list(r)for r in scene.camera.matrix_world],ortho_scale=scene.camera.data.ortho_scale))
   for kind in sheets:
    scene.view_layers[0].material_override=gray if kind=='solid'else None;scene.render.filepath=str(out/f'{kind}-{i}.png');bpy.ops.render.render(write_still=True);im=Image.open(scene.render.filepath).convert('RGBA');sheets[kind].paste(im,(i%4*256,i//4*256),im)
  for kind,sheet in sheets.items():sheet.save(out/f'{kind}-eight.png')
  contacts=[]
  for r in m['inferred_bearings']:
   vv=bounds[r['name']];contact=dict(name=r['name'],z_min=float(vv[:,2].min()),z_max=float(vv[:,2].max()),bed_bottom=30.5,top_gap=float(30.5-vv[:,2].max()),intentional_axle_overlap=.2);contacts.append(contact)
  report=dict(status='SAVED_REVIEW_RENDERED; independent visual review pending',model_sha256=m['model_sha256'],cameras=cameras,wheel_ground_minima={n:float(v[:,2].min())for n,v in bounds.items()if n.startswith('Wheel rim')},bearing_contacts=contacts,limits=['Bearing/bed contact is measured in the saved model at initial pose only; no arbitrary continuous motion claim.','Wheel minima use local flat-ground convention; final mission terrain and other-asset collision audit pending.','Rim/spokes copied rigidly from retained terminal wheel; rear-wheel correspondence and entire breakup unresolved.']);(out/'report.json').write_text(json.dumps(report,indent=2)+'\n')
 finally:release()
if __name__=='__main__':main()
