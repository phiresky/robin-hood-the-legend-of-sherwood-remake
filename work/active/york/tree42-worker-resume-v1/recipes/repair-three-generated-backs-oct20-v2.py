from pathlib import Path
import os,sys,json,hashlib,math
assert os.environ.get('YORK_SAVED_READBACK_ADMITTED')=='1'
import bpy,numpy as np
from PIL import Image
from mathutils import Matrix
R=Path.cwd();L=R/'work/active/york/tree42-worker-resume-v1';S=L/'legacy-unseen-fill-input-oct20-v1';I=L/'three-projection-inputs-oct20-v1';G=L/'three-house-selected-generation-oct20-v1';O=L/'three-generated-back-repair-oct20-v2'
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
for r in json.loads((S/'transfer.json').read_text())['files']:assert sha(S/r['source'])==r['sha256']
for r in json.loads((G/'transfer.json').read_text())['files']:assert sha(G/r['destination'])==r['observed_sha256']
sys.path.insert(0,str(R/'level-editor/refinement/blender'));sys.path.insert(0,str(S/'level-editor/blender/lincoln'));import global_reproject as gr;import texture_combine as tc;import texture_unseen_fill as u
gr.COLLECTION='york Working';gr.SCENE='york Refinement';toward=np.array([0,-math.cos(math.radians(35)),math.sin(math.radians(35))]);results=[]
for validation in sorted(I.rglob('validation.json')):
 d=json.loads(validation.read_text());aid=d['asset_id'];worker=validation.parent/'worker.blend';packet=next((G/'verified').rglob(aid));manifest=json.loads((packet/'views.json').read_text());raw=next(packet.rglob('generated-raw.png'));selected=next(packet.rglob('generated-preserved.png'));sheet=np.array(Image.open(raw).convert('RGBA'));solid=np.array(Image.open(packet/'solid.png').convert('RGBA'))[:,:,3]>0
 bpy.ops.wm.open_mainfile(filepath=str(worker));bpy.context.window.scene=bpy.data.scenes[gr.SCENE];scene=u.full_scene(gr);geometry=u.geometry_record(scene);byname={r['object'].name:r for r in scene.meshes};records=[byname[n] for n in (manifest.get('render_object_names') or manifest['object_names'])];corners=np.concatenate([r['corners'] for r in records]);views=[tc.View(v,sheet.shape[0]) for v in manifest['views']];depths=[tc.zbuffer(v,corners) for v in views];ious={str(v.index):tc.silhouette_iou(dep,solid[v.crop['top']:v.crop['top']+v.crop['height'],v.crop['left']:v.crop['left']+v.crop['width']]) for v,dep in zip(views,depths)};assert min(ious.values())>=tc.SILHOUETTE_IOU,ious
 images_before={im.name:gr.read_image(im).copy() for im in bpy.data.images if im.type=='IMAGE' and im.size[0] and im.packed_file};stats=[]
 for spec in d['layers'][0]['objects']:
  obj=bpy.data.objects[spec['object']];record=byname[obj.name];meta=spec['texel_provenance'];prov=validation.parent/'provenance-0'/Path(meta['path']).name;assert sha(prov)==meta['sha256'];ownership=np.load(prov)['ownership'];material=next(m for m in obj.data.materials if m and m.get('source_ownership_label')=='exterior');slot=list(obj.data.materials).index(material);binding=scene.slot_binding(obj,slot);im=binding['image'];assert hashlib.sha256(bytes(im.packed_file.data)).hexdigest()==meta['packed_image_sha256'];atlas=gr.read_image(im);before=atlas.copy();allowed=np.zeros(ownership.shape,bool);uv=gr.slot_uvs(obj,binding['uv']);count=0;unseen=0
  for face,rr,cc,pos,norm,inner in gr.islands(record,uv,im.size,lambda group,s=slot:record['slots'][group[0]]==s):
   if record['face_normals'][face]@toward>0:continue
   take=(ownership[rr,cc]==2)&inner
   if not take.any():continue
   rr,cc,pos,norm=rr[take],cc[take],pos[take],norm[take];allowed[rr,cc]=True;best=np.full(len(rr),-np.inf);colors=np.zeros((len(rr),3),np.uint8)
   for view,depth in zip(views,depths):
    score=norm@view.toward;candidate=(score>tc.VIEW_MIN_COSINE)&(score>best);ix=np.flatnonzero(candidate)
    if not len(ix):continue
    seen,x,y=tc.visible(view,depth,pos[ix]);rgb,inside=tc.sample(sheet,solid,view,x,y);ok=seen&inside;colors[ix[ok]]=rgb[ok];best[ix[ok]]=score[ix[ok]]
   found=np.isfinite(best);atlas[rr[found],cc[found],:3]=colors[found];count+=int(found.sum());unseen+=int((~found).sum())
  diff=np.any(atlas!=before,axis=2);assert not np.any(diff&~allowed);assert not np.any(diff&(ownership!=2));gr.write_image(im,atlas)
  stats.append({'object':obj.name,'sampled_generated_back_texels':count,'unseen_generated_back_texels':unseen,'changed_pixels':int(diff.sum()),'protected_original_and_unknown_changed':0,'after_rgba_sha256':hashlib.sha256(atlas.tobytes()).hexdigest()})
 assert u.geometry_record(u.full_scene(gr))==geometry;expected={im.name:gr.read_image(im).copy() for im in bpy.data.images if im.name in images_before};dest=O/aid;dest.mkdir();out=dest/'worker.blend';bpy.ops.wm.save_as_mainfile(filepath=str(out));bpy.ops.wm.open_mainfile(filepath=str(out));bpy.context.window.scene=bpy.data.scenes[gr.SCENE];assert u.geometry_record(u.full_scene(gr))==geometry
 for name,a in expected.items():assert np.array_equal(gr.read_image(bpy.data.images[name]),a),name
 result={'asset':aid,'worker_in_sha256':sha(worker),'worker_out_sha256':sha(out),'raw_sha256':sha(raw),'selected_composite_sha256':sha(selected),'silhouette_iou':ious,'objects':stats,'saved_reload_geometry_and_pixels_equal':True,'scope':'Only interior texels classified generated (2) on faces not facing original artwork camera. Original-source, unknown, bounded, front-facing pixels unchanged. Raw API output reused; no synthesis.'};results.append(result);(O/'report.json').write_text(json.dumps({'status':'PRIVATE_CORRECTIONS_PENDING_SAVED_VIEW_REVIEW','rows':results,'canonical_writes':False},indent=2)+'\n');print(aid,stats,flush=True)
