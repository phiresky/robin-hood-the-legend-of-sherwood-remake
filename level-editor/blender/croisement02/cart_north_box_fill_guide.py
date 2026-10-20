"""Render a saved-material editable-region witness; never infer scope from gray RGB."""
import argparse,json,hashlib,math,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3];sys.path.insert(0,str(ROOT/'level-editor/refinement'))
from render_slots import acquire,release

def main():
 p=argparse.ArgumentParser();p.add_argument('--pool',required=True);a=p.parse_args(sys.argv[sys.argv.index('--')+1:]);d=ROOT/'level-editor/work/active/croisement02/cart-motion-completion-oct13-v1/north-cart/box-texture-input-v1';r=json.loads((d/'scope.json').read_text());assert hashlib.sha256((d/'input-model.blend').read_bytes()).hexdigest()==r['editable_sha256'];acquire(directory=a.pool)
 try:
  import bpy,numpy as np
  from PIL import Image
  from mathutils import Vector
  bpy.ops.wm.open_mainfile(filepath=str(d/'input-model.blend'));scene=bpy.context.scene;box=next(o for o in scene.objects if o.name=='Detached finite box');original=[m for m in box.data.materials];scene.render.resolution_x=scene.render.resolution_y=256
  def guide(name,source=False):
   mat=bpy.data.materials.new(name);mat.use_nodes=True;n=mat.node_tree.nodes;n.clear();l=mat.node_tree.links;em=n.new('ShaderNodeEmission');em.inputs[0].default_value=(1,1,1,1);out=n.new('ShaderNodeOutputMaterial');l.new(em.outputs[0],out.inputs[0])
   if source:
    tex=n.new('ShaderNodeTexImage');tex.image=next(n.image for n in original[0].node_tree.nodes if n.type=='TEX_IMAGE');tex.interpolation='Closest';tex.extension='CLIP';uv=n.new('ShaderNodeUVMap');uv.uv_map='Native target projection';l.new(uv.outputs[0],tex.inputs[0]);inv=n.new('ShaderNodeMath');inv.operation='SUBTRACT';inv.inputs[0].default_value=1;l.new(tex.outputs['Alpha'],inv.inputs[1]);l.new(inv.outputs[0],em.inputs[0])
   return mat
  guides=[guide('Source protection guide',True),guide('Unknown surface guide')];points=[box.matrix_world@Vector(p)for p in box.bound_box];lo=Vector(tuple(min(p[i]for p in points)for i in range(3)));hi=Vector(tuple(max(p[i]for p in points)for i in range(3)));center=(lo+hi)/2;scene.camera.data.ortho_scale=(hi-lo).length*1.25;actual=Image.new('RGB',(1024,512),'#122337');mask=np.zeros((512,1024),np.uint8);counts=[]
  for i in range(8):
   angle=i*math.tau/8;direction=Vector((math.sin(angle)*math.cos(math.radians(35)),-math.cos(angle)*math.cos(math.radians(35)),math.sin(math.radians(35))));scene.camera.location=center+direction*1000;scene.camera.rotation_euler=(center-scene.camera.location).to_track_quat('-Z','Y').to_euler();x=i%4*256;y=i//4*256
   for kind,mats in [('reopened',original),('editable',guides)]:
    for j,mat in enumerate(mats):box.data.materials[j]=mat
    scene.render.filepath=str(d/f'{kind}-{i}.png');bpy.ops.render.render(write_still=True);im=Image.open(scene.render.filepath).convert('RGBA')
    if kind=='reopened':actual.paste(im,(x,y),im)
    else:
     arr=np.array(im);eligible=(arr[:,:,3]>250)&(arr[:,:,0]>250);mask[y:y+256,x:x+256]=eligible*255;counts.append(int(eligible.sum()))
  actual.save(d/'reopened-input.png');Image.fromarray(mask).save(d/'editable-mask.png');arr=np.array(actual);arr[mask>0]=(.35*arr[mask>0]+.65*np.array([245,60,180])).astype(np.uint8);Image.fromarray(arr).save(d/'region-guide.png');(d/'guide-audit.json').write_text(json.dumps(dict(saved_model_sha256=r['editable_sha256'],editable_pixels_per_view=counts,editable_mask_sha256=hashlib.sha256((d/'editable-mask.png').read_bytes()).hexdigest(),reopened_input_sha256=hashlib.sha256((d/'reopened-input.png').read_bytes()).hexdigest(),limits=['Pink guide: unknown model surface only; navy background excluded. Mask derives from actual source alpha/material ownership, never RGB gray detection.','Conservative fully opaque white pixels only; antialiased boundary excluded from edit mask.','Mask is local protection evidence; provider mask forwarding is not assumed.','No material edits persisted; saved approved-geometry input remains pinned.']),indent=2)+'\n')
 finally:release()
if __name__=='__main__':main()
