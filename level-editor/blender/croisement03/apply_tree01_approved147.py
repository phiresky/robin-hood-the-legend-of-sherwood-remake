"""Overlay exactly approved visible bark samples while retaining all existing surface programs."""
import sys,json,hashlib,math,shutil
from pathlib import Path
import bpy,numpy as np
from PIL import Image
ROOT=Path(__file__).resolve().parents[3];sys.path.insert(0,str(ROOT/'level-editor/refinement'));from render_slots import acquire,release
base,proofpath,source,approvalpath,out,pool=map(Path,sys.argv[sys.argv.index('--')+1:]);assert not out.exists();sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest();proof=json.loads(proofpath.read_text());approval=json.loads(approvalpath.read_text());card=next(c for c in approval['cards']if c['revision']=='db113fc7a1bb747a');assert card['decision']=='approved';assert proof['status']=='PASS_SAVED_BARK_RECEIVERS'and not proof['full_native_overlap'];assert sha(base)==proof['model_sha256']and sha(source)==proof['source_sha256'];samples=proof['samples'];assert len(samples)==147==len({tuple(x['source'])for x in samples});pins={str(p):sha(p)for p in [base,proofpath,source,approvalpath]}
def geometry(o):return {'vertices':[list(v.co)for v in o.data.vertices],'faces':[list(p.vertices)for p in o.data.polygons],'world':list(map(list,o.matrix_world)),'uv':{u.name:[list(x.uv)for x in u.data]for u in o.data.uv_layers},'active_uv':o.data.uv_layers.active.name if o.data.uv_layers.active else None,'render_uv':[u.name for u in o.data.uv_layers if u.active_render]}
def guard():
 mem={l.split(':')[0]:int(l.split()[1])*1024 for l in Path('/proc/meminfo').read_text().splitlines()};assert mem['MemAvailable']>=10*1024**3;assert shutil.disk_usage(out.parent).free>=10*1024**3
 for p,h in pins.items():assert sha(Path(p))==h
guard();acquire(directory=pool)
try:
 guard();bpy.ops.wm.open_mainfile(filepath=str(base.resolve()));bpy.context.view_layer.update();out.mkdir();scene=bpy.context.scene;before={o.name:geometry(o)for o in scene.objects if o.type=='MESH'};src=np.array(Image.open(source).convert('RGBA'));groups={};S,C=math.sin(math.radians(35)),math.cos(math.radians(35))
 for r in samples:
  obj=scene.objects[r['receiver']];obj.data.calc_loop_triangles();face=obj.data.loop_triangles[r['triangle']].polygon_index;groups.setdefault((obj.name,face),[]).append(r['source'])
 assignments=[]
 for (name,face),pixels in groups.items():
  obj=scene.objects[name];poly=obj.data.polygons[face];old=obj.data.materials[poly.material_index];mat=old.copy();mat.name=f'Approved147 bark overlay {name} face{face}';nodes=mat.node_tree.nodes;links=mat.node_tree.links;surface=next(n for n in nodes if n.type=='OUTPUT_MATERIAL'and n.is_active_output);original=surface.inputs['Surface'].links[0].from_socket;xs,ys=zip(*pixels);l,t,r,b=min(xs),min(ys),max(xs)+1,max(ys)+1;rgba=src[t:b,l:r].copy();rgba[:,:,3]=0
  for x,y in pixels:rgba[y-t,x-l]=src[y,x]
  path=out/f'bark-{name.split()[-1]}-{face}.png';Image.fromarray(rgba).save(path);im=bpy.data.images.load(str(path.resolve()));im.pack();uvname='Approved147 source projection';uv=obj.data.uv_layers.get(uvname)or obj.data.uv_layers.new(name=uvname)
  for li in poly.loop_indices:
   v=obj.matrix_world@obj.data.vertices[obj.data.loops[li].vertex_index].co;uv.data[li].uv=((v.x-l)/(r-l),1-(-v.y*S-v.z*C-t)/(b-t))
  uvnode=nodes.new('ShaderNodeUVMap');uvnode.uv_map=uvname;tex=nodes.new('ShaderNodeTexImage');tex.image=im;tex.interpolation='Closest';tex.extension='CLIP';links.new(uvnode.outputs['UV'],tex.inputs['Vector']);em=nodes.new('ShaderNodeEmission');links.new(tex.outputs['Color'],em.inputs['Color']);mix=nodes.new('ShaderNodeMixShader');links.new(tex.outputs['Alpha'],mix.inputs[0]);links.new(original,mix.inputs[1]);links.new(em.outputs[0],mix.inputs[2]);links.new(mix.outputs[0],surface.inputs['Surface']);obj.data.materials.append(mat);poly.material_index=len(obj.data.materials)-1;assignments.append({'object':name,'face':face,'pixels':pixels,'uv_layer':uvname,'source_box':[l,t,r,b],'image':path.name,'image_sha256':sha(path),'retained_material':old.name,'overlay_material':mat.name})
 for name,old in before.items():
  o=scene.objects[name]
  if old['active_uv']is not None:o.data.uv_layers.active=o.data.uv_layers[old['active_uv']]
  for u in o.data.uv_layers:u.active_render=u.name in old['render_uv']
 model=out/'worker.blend';bpy.context.preferences.filepaths.save_version=0;bpy.ops.wm.save_as_mainfile(filepath=str(model.resolve()));bpy.ops.wm.open_mainfile(filepath=str(model.resolve()));scene=bpy.context.scene
 for name,old in before.items():
  after=geometry(scene.objects[name]);assert old['vertices']==after['vertices']and old['faces']==after['faces']and old['world']==after['world'];assert all(after['uv'][k]==v for k,v in old['uv'].items());assert (old['active_uv'] is None or after['active_uv']==old['active_uv'])and (not old['render_uv'] or after['render_uv']==old['render_uv'])
 for row in assignments:
  o=scene.objects[row['object']];mat=o.data.materials[o.data.polygons[row['face']].material_index];assert mat.name==row['overlay_material'];images=[n.image for n in mat.node_tree.nodes if n.type=='TEX_IMAGE'and n.image and n.image.name==row['image']];assert len(images)==1;assert hashlib.sha256(bytes(images[0].packed_file.data)).hexdigest()==row['image_sha256']
 report={'status':'APPROVED147_PROJECTED_ON_UNCHANGED_SAVED_RECEIVERS','pins':pins,'approval_revision':card['revision'],'model_sha256':sha(model),'samples':147,'assignments':assignments,'geometry_transforms_and_existing_uvs_exact':True,'outside_sample_shader':'Existing original surface connected unchanged wherever new source mask alpha is0','limitations':['Source assignment only; whole geometry, gray hidden bark fill, free-camera depth and bank ownership remain pending.','Source RGB images are untouched exact crop samples; GPU browser sampling remains separate.']};(out/'receipt.json').write_text(json.dumps(report,indent=2)+'\n');print({'samples':147,'polygons':len(assignments),'model_sha256':sha(model)})
finally:release()
