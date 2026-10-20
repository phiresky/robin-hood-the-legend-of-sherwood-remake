"""Private append-only generated RGB projection retaining all original physical alpha."""
import sys,json,struct,hashlib,math,copy,io
from pathlib import Path
import numpy as np
from PIL import Image
from scipy.spatial.transform import Rotation
model,experiment,out=map(Path,sys.argv[1:4]);donor_radius=int(sys.argv[4])if len(sys.argv)>4 else 0;assert donor_radius in (0,1,2);assert not out.exists();sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest();approval=json.loads((experiment/'approval.json').read_text());assert sha(model)==approval['model_sha256'];g=experiment/'generation-short-no-mask-with-lighting-openrouter-with-auxiliary';review=json.loads((g/'prebake-review.json').read_text());assert review['status'].startswith('SUITABLE_FOR_SCOPED_PROJECTION');assert sha(g/'generated-preserved.png')==review['files'][str((g/'generated-preserved.png').relative_to(experiment))]
raw=model.read_bytes();n=struct.unpack_from('<I',raw,12)[0];doc=json.loads(raw[20:20+n]);before=copy.deepcopy(doc);blob=bytearray(raw[28+n:]);oldblob=bytes(blob);pixels=np.array(Image.open(g/'generated-preserved.png').convert('RGBA'));mask=np.array(Image.open(experiment/'mask.png').convert('RGBA'))[:,:,3]==0;assert pixels.shape==(1024,2048,4);atlas=pixels.copy();atlas[~mask,:3]=100;atlas[:,:,3]=255;donor_count=0;donor_max=0.0;support=mask.copy()
if donor_radius:
 from scipy.ndimage import distance_transform_edt
 coverage=np.array(Image.open(experiment/'coverage-mask.png').convert('L'))>0;distance,nearest=distance_transform_edt(~mask,return_indices=True);yy,xx=np.indices(mask.shape);eligible=~mask&coverage&(distance<=donor_radius)&(yy//512==nearest[0]//512)&(xx//512==nearest[1]//512);atlas[eligible,:3]=pixels[nearest[0][eligible],nearest[1][eligible],:3];support|=eligible;donor_count=int(eligible.sum());donor_max=float(distance[eligible].max())if eligible.any()else 0.0
# Diagnostic fallback is neutral gray. Only approved editable generated pixels supply color.
buf=io.BytesIO();Image.fromarray(atlas).save(buf,format='PNG');encoded=buf.getvalue()
def addbytes(data):
 blob.extend(b'\0'*(-len(blob)%4));offset=len(blob);blob.extend(data);i=len(doc['bufferViews']);doc['bufferViews'].append({'buffer':0,'byteOffset':offset,'byteLength':len(data)});return i
def array(i):
 a=doc['accessors'][i];b=doc['bufferViews'][a['bufferView']];dtype=np.dtype({5126:'<f4',5125:'<u4',5123:'<u2',5121:'u1'}[a['componentType']]);cols={'SCALAR':1,'VEC2':2,'VEC3':3,'VEC4':4}[a['type']];return np.ndarray((a['count'],cols),dtype=dtype,buffer=blob,offset=b.get('byteOffset',0)+a.get('byteOffset',0),strides=(b.get('byteStride',cols*dtype.itemsize),dtype.itemsize)).copy()
def uvaccess(values):
 values=np.asarray(values,dtype='<f4');i=len(doc['accessors']);doc['accessors'].append({'bufferView':addbytes(values.tobytes()),'componentType':5126,'count':len(values),'type':'VEC2'});return i
image=len(doc['images']);doc['images'].append({'name':'Tree18 approved generated unknown RGB','mimeType':'image/png','bufferView':addbytes(encoded)});sampler=len(doc.setdefault('samplers',[]));doc['samplers'].append({'magFilter':9728,'minFilter':9728,'wrapS':33071,'wrapT':33071});texture=len(doc['textures']);doc['textures'].append({'source':image,'sampler':sampler});matmap={}
for i,m in enumerate(before['materials']):
 if 'UNKNOWN'not in m.get('name',''):continue
 new=copy.deepcopy(m);new['name']=m['name']+' / generated RGB candidate';pbr=new['pbrMetallicRoughness'];alpha=pbr.get('baseColorFactor',[1,1,1,1])[3];pbr['baseColorFactor']=[0,0,0,alpha];pbr['metallicFactor']=0;new.setdefault('extensions',{}).pop('KHR_materials_unlit',None);new['extensions']['KHR_materials_specular']={'specularFactor':0};new['emissiveFactor']=[1,1,1];new['emissiveTexture']={'index':texture,'texCoord':1};matmap[i]=len(doc['materials']);doc['materials'].append(new)
if 'KHR_materials_specular'not in doc.setdefault('extensionsUsed',[]):doc['extensionsUsed'].append('KHR_materials_specular')
parents={child:i for i,node in enumerate(doc['nodes'])for child in node.get('children',[])};worlds={}
def world(i):
 if i in worlds:return worlds[i]
 node=doc['nodes'][i]
 if 'matrix'in node:m=np.array(node['matrix']).reshape(4,4).T
 else:
  scale=[1,1,1]if node.get('name','').startswith('tree18-source-phase-')else node.get('scale',[1,1,1]);m=np.eye(4);m[:3,:3]=Rotation.from_quat(node.get('rotation',[0,0,0,1])).as_matrix()@np.diag(scale);m[:3,3]=node.get('translation',[0,0,0])
 if i in parents:m=world(parents[i])@m
 worlds[i]=m;return m
center=np.array([-28.,-15.,190.]);directions=[];axes=[]
for v in range(8):
 a=v*math.pi/4;d=np.array([math.sin(a)*math.cos(math.radians(35)),-math.cos(a)*math.cos(math.radians(35)),math.sin(math.radians(35))]);right=np.cross([0,0,1],d);right/=np.linalg.norm(right);up=np.cross(d,right);directions.append(d);axes.append((right,up))
def project(points,v):
 right,up=axes[v];q=points-center;return np.stack([(v%4)*512+(q@right/620+.5)*512,(v//4)*512+(.5-q@up/620)*512],1)
records=[];processed={}
for ni,node in enumerate(doc['nodes']):
 if 'mesh'not in node:continue
 mi=node['mesh'];matrix=world(ni)
 if mi in processed:assert np.allclose(processed[mi],matrix);continue
 processed[mi]=matrix
 for pi,prim in enumerate(doc['meshes'][mi]['primitives']):
  material=prim.get('material');
  if material not in matmap:continue
  assert 'TEXCOORD_1'not in prim['attributes'];vertices=array(prim['attributes']['POSITION']);vertices=vertices@matrix[:3,:3].T+matrix[:3,3];vertices=vertices[:,[0,2,1]]*np.array([1,-1,1]);tri=array(prim['indices']).reshape(-1,3);parent=np.arange(len(vertices))
  def find(i):
   while parent[i]!=i:parent[i]=parent[parent[i]];i=parent[i]
   return i
  for t in tri:
   root=find(int(t[0]))
   for v in t[1:]:parent[find(int(v))]=root
  groups={}
  for i in np.unique(tri):groups.setdefault(find(int(i)),[]).append(int(i))
  triangle_groups={}
  for t in tri:triangle_groups.setdefault(find(int(t[0])),[]).append(t)
  uvs=np.zeros((len(vertices),2),np.float32);stats={};components=[];double=before['materials'][material].get('doubleSided',False)
  for root,indices in groups.items():
   inds=np.array(indices);selected=np.asarray(triangle_groups[root]);normal=np.cross(vertices[selected[:,1]]-vertices[selected[:,0]],vertices[selected[:,2]]-vertices[selected[:,0]]).sum(0);length=np.linalg.norm(normal)
   if length<1e-12:normal=np.array([0,1,0])
   else:normal/=length
   probes=np.vstack([vertices[inds].mean(0),vertices[inds][np.linspace(0,len(inds)-1,min(12,len(inds))).astype(int)]]);choices=[]
   for v,d in enumerate(directions):
    facing=abs(normal@d)if double else normal@d
    if facing<=.05:continue
    q=project(probes,v);ij=np.floor(q).astype(int);inside=(ij[:,0]>=v%4*512)&(ij[:,0]<(v%4+1)*512)&(ij[:,1]>=v//4*512)&(ij[:,1]<(v//4+1)*512);supported=np.zeros(len(probes),bool);supported[inside]=support[ij[inside,1],ij[inside,0]];choices.append((float(supported.mean()),float(facing),-v,v))
   chosen=max(choices)[3]if choices else 4;q=project(vertices[inds],chosen);uvs[inds]=q/[2048,1024];stats[str(chosen)]=stats.get(str(chosen),0)+1;components.append({'vertices':len(inds),'view':chosen,'editable_probe_fraction':max(choices)[0]if choices else 0})
  prim['attributes']['TEXCOORD_1']=uvaccess(uvs);prim['attributes'].setdefault('TEXCOORD_0',prim['attributes']['TEXCOORD_1']);prim['material']=matmap[material];records.append({'node':node.get('name'),'mesh':mi,'primitive':pi,'old_material':material,'new_material':prim['material'],'components':len(groups),'view_components':stats,'minimum_editable_probe_fraction':min(c['editable_probe_fraction']for c in components),'unsupported_components':sum(c['editable_probe_fraction']==0 for c in components)})
assert bytes(blob[:len(oldblob)])==oldblob
for key in ['nodes','animations','skins','scenes']:assert doc.get(key)==before.get(key)
for key in ['materials','images','textures','accessors','bufferViews']:assert doc[key][:len(before[key])]==before[key]
for mi,mesh in enumerate(before['meshes']):
 for pi,old in enumerate(mesh['primitives']):
  new=doc['meshes'][mi]['primitives'][pi];assert new['indices']==old['indices'];assert all(new['attributes'][k]==v for k,v in old['attributes'].items());assert {k:v for k,v in new.items()if k not in ('attributes','material')}=={k:v for k,v in old.items()if k not in ('attributes','material')}
doc['buffers'][0]['byteLength']=len(blob);enc=json.dumps(doc,separators=(',',':')).encode();enc+=b' '*(-len(enc)%4);blob.extend(b'\0'*(-len(blob)%4));out.mkdir();target=out/'model.glb';target.write_bytes(struct.pack('<III',0x46546c67,2,28+len(enc)+len(blob))+struct.pack('<II',len(enc),0x4e4f534a)+enc+struct.pack('<II',len(blob),0x004e4942)+blob);(out/'receipt.json').write_text(json.dumps({'status':'PRIVATE_PROJECTED_GENERATED_RGB_REQUIRES_SAVED_REVIEW','input_sha256':sha(model),'output_sha256':sha(target),'generated_sha256':sha(g/'generated-preserved.png'),'original_binary_prefix_exact':True,'original_geometry_attributes_indices_exact':True,'original_materials_images_animation_nodes_exact':True,'physical_alpha':'Original base alpha factor/texture/UV/cutoff retained; only generated emission and separateUV1 added to UNKNOWN primitives','records':records,'inferred_generated_donors':{'radius_pixels':donor_radius,'filled_sheet_cells':donor_count,'maximum_distance':donor_max,'rule':'Same-view nearest approved editable generated RGB, within original tree coverage, used only by UNKNOWN physical materials. Original input/generated-preserved and protected physical materials unchanged.'},'limits':['View selection is a same-crown generated-material projection, not new source evidence or a per-texel first-hit guarantee','Only approved editable guide pixels supply generated RGB directly or through the recorded bounded same-crown donor rule; unsupported projection pixels remain gray','Other animation-phase backs reuse phase00 generated material, retaining their exact existing geometry and alpha','All saved views and all14 source phases must be reviewed before readiness']},indent=2)+'\n');print({'receivers':len(records),'unsupported_components':sum(r['unsupported_components']for r in records),'output':str(target)})
