"""Bounded same-face repair of rejected generated edge samples; source stays exact."""
from pathlib import Path
import sys,json,hashlib
import numpy as np
from scipy.ndimage import distance_transform_edt
R=Path.cwd();sys.path[:0]=[str(R/'level-editor/refinement'),str(R/'level-editor/refinement/blender')]
import bpy
from render_slots import acquire,release
from render_multiview_asset import render
D=R/'level-editor/work/active/croisement02/log-trap-completion-oct13-v1';V1=D/'approved-v46-texture-baked-oct20-v1';V3=D/'approved-v46-texture-baked-oct20-v3';O=D/'approved-v46-texture-baked-oct20-v4';I=D/'approved-v46-texture-input-oct20-v1'
acquire(directory=Path('/home/phire/data/dev/2026/robin-hood-the-legend-of-sherwood/level-editor/work/needs-review/lincoln-refinement/render-slots'))
try:
 O.mkdir(exist_ok=False);bpy.ops.wm.open_mainfile(filepath=str(V3/'model.blend'))
 report=json.loads((V3/'report.json').read_text());previous=json.loads((V1/'report.json').read_text());rows=[]
 for row,old in zip(report['layers'][0]['objects'],previous['layers'][0]['objects']):
  obj=bpy.data.objects[row['object']];p=np.load(row['texel_provenance']['path'])['ownership'];p1=np.load(old['texel_provenance']['path'])['ownership'];mat=next(m for m in obj.data.materials if m and m.get('source_ownership_bake'));im=next(n.image for n in mat.node_tree.nodes if n.type=='TEX_IMAGE');w,h=im.size;v=np.empty(w*h*4,np.float32);im.pixels.foreach_get(v);a=v.reshape(h,w,4);before=a.copy();uv=obj.data.uv_layers.active
  # Only already-generated blue contamination is rejected; this never defines object coverage.
  blue=(p==2)&(a[:,:,2]>a[:,:,0]*1.15+.01)&(a[:,:,2]>a[:,:,1]*1.1+.01)
  rejected=((p1==2)&(p==0))|blue;changed=np.zeros((h,w),bool);face_rows=[]
  for face in obj.data.polygons:
   points=np.array([uv.data[i].uv[:] for i in face.loop_indices])*[w,h];lo=np.maximum(np.floor(points.min(0)).astype(int)-2,0);hi=np.minimum(np.ceil(points.max(0)).astype(int)+2,[w,h]);x0,y0=lo;x1,y1=hi
   if x1<=x0 or y1<=y0:continue
   sl=np.s_[y0:y1,x0:x1];donor=(p[sl]==2)&~blue[sl]
   if not donor.any():continue
   dist,idx=distance_transform_edt(~donor,return_indices=True);target=rejected[sl]&(dist<=6)&~changed[sl]
   if not target.any():continue
   yy,xx=np.nonzero(target);gy,gx=y0+yy,x0+xx;dy,dx=y0+idx[0][target],x0+idx[1][target]
   a[gy,gx,:3]=before[dy,dx,:3];changed[gy,gx]=True
   face_rows.append({'face':face.index,'texels':int(target.sum()),'max_distance_texels':float(dist[target].max())})
  assert np.array_equal(a[p==1],before[p==1]);assert np.array_equal(a[:,:,3],before[:,:,3]);assert not np.any(changed&(p==1))
  im.pixels.foreach_set(a.ravel());im.update();im.pack();rows.append({'object':obj.name,'repaired_texels':int(changed.sum()),'blue_generated_before':int(blue.sum()),'blue_generated_remaining':int(np.count_nonzero(blue&~changed)),'faces':face_rows})
 bpy.ops.file.pack_all();bpy.ops.wm.save_as_mainfile(filepath=str(O/'model.blend'));(O/'repair.json').write_text(json.dumps({'scope':'Existing generated or newly excluded generated edge texels only; same face donors within six atlas texels. Source RGBA and all alpha unchanged.','objects':rows,'geometry_changed':False},indent=2)+'\n');bpy.ops.wm.open_mainfile(filepath=str(O/'model.blend'));render(I/'actual-frames.json',O/'actual',width=384)
finally:release()
