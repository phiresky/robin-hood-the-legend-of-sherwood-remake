from pathlib import Path
import os,sys,json,hashlib,math
assert os.environ.get('YORK_SAVED_READBACK_ADMITTED')=='1'
import bpy,numpy as np
from PIL import Image
R=Path.cwd();L=R/'work/active/york/tree42-worker-resume-v1';S=L/'source-projection-inputs-oct20-v1';O=L/'three-source-pixel-audit-oct20-v5';main='/home/phire/data/dev/2026/robin-hood-the-legend-of-sherwood/';sys.path.insert(0,str(L/'legacy-unseen-fill-input-oct20-v1/level-editor/blender/lincoln'));import global_reproject as gr,texture_unseen_fill as u
gr.COLLECTION='york Working';gr.SCENE='york Refinement'
def bound(path):assert path.startswith(main);return S/path[len(main):]
for r in json.loads((L/'three-visible-texel-diagnostic-oct20-v4/source-projection-request.json').read_text())['files']:assert hashlib.sha256((S/r['path']).read_bytes()).hexdigest()==r['sha256']
inv=json.loads(next(S.rglob('manifest.json')).read_text());inventory={x['index']:x for x in inv['masks']};maskdir=next(S.rglob('manifest.json')).parent;results=[]
for samples in json.loads((L/'three-visible-texel-diagnostic-oct20-v4/report.json').read_text())['rows']:
 aid=samples['asset'];worker=L/'three-generated-surface-repair-oct20-v3'/aid/'worker.blend';assert hashlib.sha256(worker.read_bytes()).hexdigest()==samples['model_sha256'];bpy.ops.wm.open_mainfile(filepath=str(worker));bpy.context.window.scene=bpy.data.scenes[gr.SCENE];scene=u.full_scene(gr);byname={r['object'].name:r for r in scene.meshes};vp=next((L/'three-projection-inputs-oct20-v1').rglob(aid+'/validation.json'));validation=json.loads(vp.read_text());layer=validation['layers'][0];source=bound(layer['source']);image=bpy.data.images.load(str(source),check_existing=False);rgba=gr.read_image(image);H,W=rgba.shape[:2];constraints=json.loads(bound(validation['source_mask_manifest']).read_text())['projections']['exterior']['assignments'];mapping={a['source_node']:a['mask_indices']for a in constraints};rows=[]
 for sample in samples['samples']:
  if sample.get('ownership')!=1 or sample['view']!=2:continue
  obj=bpy.data.objects[sample['object']];rec=byname[obj.name];face=sample['face'];slot=obj.data.polygons[face].material_index;binding=scene.slot_binding(obj,slot);im=binding['image'];atlas=gr.read_image(im);uv=gr.slot_uvs(obj,binding['uv']);rr,cc=sample['texel'];position=None
  for f,rs,cs,points,normals,inside in gr.islands(rec,uv,im.size,lambda group,s=slot:rec['slots'][group[0]]==s):
   if f!=face:continue
   ids=np.flatnonzero((rs==rr)&(cs==cc))
   if len(ids):position=points[ids[0]];normal=normals[ids[0]];break
  assert position is not None
  sx=int(np.floor(position[0]));sy=int(np.floor(H+position[1]*math.sin(math.radians(35))+position[2]*math.cos(math.radians(35))));assert 0<=sx<W and 0<=sy<H;expected=rgba[sy,sx];actual=atlas[rr,cc];allowed=[]
  for index in mapping[obj['source_node']]:
   m=inventory[index];x=sx-m['box_top_left'][0];y=H-1-sy-m['box_top_left'][1];mask=np.array(Image.open(maskdir/m['png']).convert('L'))
   if 0<=y<mask.shape[0]and 0<=x<mask.shape[1]and mask[y,x]>0:allowed.append(index)
  rows.append({'object':obj.name,'face':face,'review_pixel':sample['pixel'],'atlas_texel':[rr,cc],'world_position':position.tolist(),'source_pixel_top_origin':[sx,H-1-sy],'source_rgba':expected.tolist(),'atlas_rgba':actual.tolist(),'max_channel_delta':int(np.abs(actual.astype(int)-expected.astype(int)).max()),'matching_native_masks':allowed,'original_camera_facing_cosine':float(normal@np.array([0,-math.cos(math.radians(35)),math.sin(math.radians(35))]))})
 results.append({'asset':aid,'worker_sha256':samples['model_sha256'],'source_sha256':hashlib.sha256(source.read_bytes()).hexdigest(),'samples':rows})
(O/'report.json').write_text(json.dumps({'status':'READ_ONLY_EXACT_SOURCE_PIXEL_ATTRIBUTION','models_modified':False,'rows':results},indent=2)+'\n')
