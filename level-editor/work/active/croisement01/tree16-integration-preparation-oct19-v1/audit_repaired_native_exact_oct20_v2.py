from pathlib import Path
import bpy,sys,math,json,hashlib,numpy as np
from PIL import Image
from mathutils import Vector
B=Path(__file__).resolve().parent;P=B/'inferred-foot-contour-filter-repair-oct20-v1';R=Path.cwd()
original=B.parent/'tree16-root-input-oct19-v1/level-editor/work/active/croisement01/operations/approved-next24-next25-integration-v1/tree16-contrasting-inputs-v3/combined-candidate-v2/model.blend';bpy.ops.wm.open_mainfile(filepath=str(original));context=bpy.data.images['context.png'];source=np.array(context.pixels[:]).reshape(context.size[1],context.size[0],4).copy();(P/'original-native-context.png').write_bytes(bytes(context.packed_file.data));
model=P/'model.blend';bpy.ops.wm.open_mainfile(filepath=str(model));o=next(o for o in bpy.context.scene.objects if o.type=='MESH'and o.get('source_node')=='scenery-tree16-wood');q=R/'level-editor/work/active/croisement01/tree16-native-audit-inputs-oct20-v1/level-editor/work/active/croisement01/recovery-oct12-v1/northern-tree16-qualified-role-v11/qualified-mask-crop.png';mask=np.array(Image.open(q))>127;ys,xs=np.where(mask);cache={};si=math.sin(math.radians(35));co=math.cos(math.radians(35));direction=Vector((0,-co,si));miss=[];wrong=[];errors=[];six=[[45,75],[80,124],[79,136],[56,188],[52,262],[88,283]];grazing=[]
for yy,xx in zip(ys,xs):
 base=Vector((897+float(xx)+.5,-674.714258574312,(387-yy-.5)/co));hit,loc,normal,fi=o.ray_cast(base+direction*2000,-direction)
 if not hit:miss.append([int(xx),int(yy)]);continue
 face=o.data.polygons[fi];mat=o.data.materials[face.material_index];textures=[n for n in mat.node_tree.nodes if n.type=='TEX_IMAGE'and n.image];assert len(textures)==1,mat.name;tex=textures[0];uvnode=tex.inputs['Vector'].links[0].from_node;uv=o.data.uv_layers[uvnode.uv_map];v=np.array([o.data.vertices[i].co for i in face.vertices]);bary=np.linalg.lstsq(np.stack([v[1]-v[0],v[2]-v[0]],axis=1),np.array(loc)-v[0],rcond=None)[0];weights=np.array([1-bary.sum(),*bary]);t=np.sum(np.array([uv.data[i].uv[:]for i in face.loop_indices])*weights[:,None],axis=0);im=tex.image
 if im.name not in cache:cache[im.name]=np.array(im.pixels[:]).reshape(im.size[1],im.size[0],4)
 ix=min(im.size[0]-1,max(0,int(t[0]*im.size[0])));iy=min(im.size[1]-1,max(0,int(t[1]*im.size[1])));actual=cache[im.name][iy,ix,:3];expected=source[source.shape[0]-1-yy,xx,:3];error=float(abs(actual-expected).max());errors.append(error)
 if error>1/255+.00001:wrong.append([int(xx),int(yy),error])
 if [int(xx),int(yy)]in six:grazing.append({'xy':[int(xx),int(yy)],'max_error':error,'material':mat.name,'atlas_xy':[ix,iy]})
report={'status':'PASS'if not miss and not wrong else 'HOLD_NATIVE_COLOR_DIFFERENCES','model_sha256':hashlib.sha256(model.read_bytes()).hexdigest(),'native_pixels':len(xs),'missing':miss,'color_difference_over_1_byte':len(wrong),'examples':wrong[:30],'maximum_float_channel_error':max(errors),'six_grazing':grazing};(P/'native-source-audit.json').write_text(json.dumps(report,indent=2)+'\n');print(report)
assert report['status']=='PASS'
