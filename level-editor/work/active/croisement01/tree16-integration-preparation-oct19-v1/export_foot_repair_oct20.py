"""Private candidate export only; authored scenery, never a guessed native obstacle."""
from pathlib import Path
import hashlib,json,sys
import bpy
P=Path(__file__).resolve().parent;W=Path.cwd();B=P.parent/'tree16-root-input-oct19-v1';rel='level-editor/work/active/croisement01/operations/approved-next24-next25-integration-v1/tree16-contrasting-inputs-v3/combined-candidate-v2';model=P/'inferred-foot-contour-filter-repair-oct20-v1/model.blend';sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
for row in json.loads((B/'transfer.json').read_text())['files']:assert sha(B/row['relative'])==row['sha256']
assert sha(model)=='11a6375ababe77187244e8359446aad160bfe1ebfd7a013c02cb07865fe7acc3'
bpy.ops.wm.open_mainfile(filepath=str(model));objects=[o for o in bpy.context.scene.objects if o.type=='MESH'and not o.hide_render]
assert len(objects)==2 and {o.get('source_node')for o in objects}=={'scenery-tree16-wood','foliage-tree16-inferred-crown'}
for o in objects:
 assert o.get('asset_group')=='croisement01-tree-16'
 assert all(o.get(k)is None for k in ['source_obstacle','mission_patch_profile','obstacle_local_game'])
# Current ground is a hash-bound identity-node quad at scene Z=0.
import struct
C=B/'ownership-context';T=C/'level-editor/library/3d-assets/croisement01/croisement01-terrain/model.glb'
for row in json.loads((C/'transfer.json').read_text())['files']:assert sha(C/row['relative'])==row['sha256']
raw=T.read_bytes();ln=struct.unpack_from('<I',raw,12)[0];g=json.loads(raw[20:20+ln]);assert g['nodes']==[{'name':'ground','mesh':0}]
binary=raw[28+ln:];positions=[struct.unpack_from('<fff',binary,i*20)for i in range(4)];assert all(v[2]==0 for v in positions)
xmin,xmax=min(v[0]for v in positions),max(v[0]for v in positions);ymin,ymax=min(v[1]for v in positions),max(v[1]for v in positions)
wood=next(o for o in objects if o['source_node']=='scenery-tree16-wood');points=[wood.matrix_world@v.co for v in wood.data.vertices]
parent=list(range(len(points)))
def find(i):
 while parent[i]!=i:parent[i]=parent[parent[i]];i=parent[i]
 return i
for e in wood.data.edges:
 a,b=e.vertices;parent[find(a)]=find(b)
groups={}
for i,v in enumerate(points):groups.setdefault(find(i),[]).append(v)
contacts=[]
wood.data.calc_loop_triangles()
for component,vs in groups.items():
 lo=min(v.z for v in vs);hi=max(v.z for v in vs);crossings=[]
 for tri in wood.data.loop_triangles:
  if find(tri.vertices[0])!=component:continue
  vv=[points[i]for i in tri.vertices]
  if min(v.z for v in vv)<0<max(v.z for v in vv):
   for a,b in zip(vv,vv[1:]+vv[:1]):
    if a.z*b.z<0:crossings.append(a+(b-a)*(-a.z/(b.z-a.z)))
 feet=[v for v in vs if abs(v.z)<0.02];contact_points=crossings+feet
 inside=bool(contact_points) and all(xmin<=v.x<=xmax and ymin<=v.y<=ymax for v in contact_points)
 contacts.append({'vertices':len(vs),'minimum_z':lo,'maximum_z':hi,'plane_intersection_points':len(crossings),'near_plane_vertices':len(feet),'contact_inside_current_ground':inside,'meets_current_plane':lo<=0.02 and hi>0 and inside,'buried_depth':max(0,-lo)})
contact={'status':'PASS_SUPPORT_ONLY' if all(c['meets_current_plane']for c in contacts) else 'HOLD','terrain_sha256':sha(T),'tree_model_sha256':sha(model),'wood_components':contacts,'claim':'Each connected wood component crosses or touches exact current ground within terrain bounds. Buried root depth disclosed; no source, appearance, whole-neighborhood or runtime completeness claim.'}
(P/'current-ground-contact-v2.json').write_text(json.dumps(contact,indent=2)+'\n')
assert contact['status']=='PASS_SUPPORT_ONLY','Current plane support needs review'
assert 'Croisement01 Working'not in bpy.data.collections
c=bpy.data.collections.new('Croisement01 Working');bpy.context.scene.collection.children.link(c)
for o in objects:c.objects.link(o)
sys.path.insert(0,str(W/'level-editor/refinement/blender'));from export_editor import export_editor
# Export-only normalization of an emission-only foliage shader. Never save over the approved source.
crown=next(o for o in objects if o['source_node']=='foliage-tree16-inferred-crown')
assert len(crown.data.materials)==1
original_material=crown.data.materials[0];bsdf=next(n for n in original_material.node_tree.nodes if n.type=='BSDF_PRINCIPLED')
shader_values={k:list(bsdf.inputs[k].default_value) if k in ('Base Color','Emission Color') else bsdf.inputs[k].default_value for k in ('Base Color','Emission Color','Emission Strength','Metallic','Roughness','Specular IOR Level')}
(P/'export-foot-shader-values-v1.json').write_text(json.dumps(shader_values,indent=2)+'\n')
assert not bsdf.inputs['Base Color'].is_linked
assert bsdf.inputs['Emission Color'].is_linked and bsdf.inputs['Alpha'].is_linked
emission=bsdf.inputs['Emission Color'].links[0].from_node;alpha=bsdf.inputs['Alpha'].links[0].from_node
assert emission==alpha and emission.type=='TEX_IMAGE'
assert all(abs(v)<1e-8 for v in bsdf.inputs['Base Color'].default_value[:3]),'Need evaluate residual diffuse contribution before unlit export'
assert abs(bsdf.inputs['Emission Strength'].default_value-1)<1e-8,'Need preserve non-unit emission strength'
assert abs(bsdf.inputs['Specular IOR Level'].default_value-.5)<1e-8,'Unexpected specular value requires explicit export mapping'
temporary=original_material.copy();assert not temporary.get('foliage_unlit',False)
bs=next(n for n in temporary.node_tree.nodes if n.type=='BSDF_PRINCIPLED');tex=bs.inputs['Emission Color'].links[0].from_node
temporary.node_tree.links.new(tex.outputs['Color'],bs.inputs['Base Color'])
crown.data.materials[0]=temporary
out=P/'export-foot-repair-v1';out.mkdir(exist_ok=False)
try:report=export_editor('Croisement01',out/'model.glb','croisement01-tree-16')
finally:crown.data.materials[0]=original_material;bpy.data.materials.remove(temporary)
assert sha(model)=='11a6375ababe77187244e8359446aad160bfe1ebfd7a013c02cb07865fe7acc3'
# Preserve authored black diffuse plus emitted image and physical opacity in glTF.
raw=(out/'model.glb').read_bytes();jlen,jtype=struct.unpack_from('<II',raw,12);assert jtype==0x4e4f534a
doc=json.loads(raw[20:20+jlen]);tail=raw[20+jlen:];changed=[]
for i,m in enumerate(doc['materials']):
 if m.get('extras',{}).get('foliage_physical_opacity') is not True:continue
 assert 'KHR_materials_unlit' not in m.get('extensions',{})
 pbr=m['pbrMetallicRoughness'];assert doc['textures'][m['emissiveTexture']['index']]==doc['textures'][pbr['baseColorTexture']['index']]
 assert m['emissiveTexture'].get('texCoord',0)==pbr['baseColorTexture'].get('texCoord',0)
 assert m['emissiveFactor']==[1,1,1] and m['alphaMode']=='MASK' and m['alphaCutoff']==.5
 assert pbr.get('metallicFactor',1)==0 and pbr.get('roughnessFactor',1)==1
 previous=pbr.get('baseColorFactor',[1,1,1,1]);assert previous==[1,1,1,1]
 pbr['baseColorFactor']=[0,0,0,1];changed.append({'material':i,'before_base_color_factor':previous,'after_base_color_factor':pbr['baseColorFactor']})
assert len(changed)==1
encoded=json.dumps(doc,separators=(',',':')).encode();encoded+=b' '*((-len(encoded))%4)
updated=struct.pack('<III',0x46546c67,2,20+len(encoded)+len(tail))+struct.pack('<II',len(encoded),0x4e4f534a)+encoded+tail
(out/'model.glb').write_bytes(updated)
assert updated[20+len(encoded):]==tail
report['temporary_emission_export_mapping']={'source_shader_values':shader_values,'physical_alpha_image_preserved':True,'source_model_unchanged':True,'black_diffuse_factor_restored':changed,'binary_geometry_and_image_chunk_unchanged_by_mapping':True,'specular_behavior_retained':True}

report.update(status='PRIVATE_FOOT_TEXTURE_CANDIDATE_PENDING_REVIEW',source_sha256=sha(model),model_sha256=sha(out/'model.glb'),canonical_changes=False,remaining='Thin teal foot rim under diagnosis; full source-domain/terrain receiver exclusions, native composite/runtime and retention checks')
(out/'report.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps(report))
