from pathlib import Path
import json,struct,math,copy,io,hashlib
import numpy as np
from PIL import Image
B=Path(__file__).resolve().parent;env={'__file__':str(B/'audit-source-ownership-v20.py')};exec((B/'audit-source-ownership-v20.py').read_text().split('rows=[]\nfor phase')[0],env);ns=env['ns'];original=ns['g'];oldacc=ns['acc'];base_rgba,_,base_owner=env['raster'](0,False);angle=math.radians(35);W=ns['world'][0];ray=np.linalg.inv(W[:3,:3])@np.array([0,math.sin(angle),math.cos(angle)]);shift=21.;thickness=.0224;O=B/'coherent-owner-body-v25';O.mkdir(exist_ok=True)
def parse(path):
 raw=path.read_bytes();n=struct.unpack_from('<I',raw,12)[0];g=json.loads(raw[20:20+n]);blob=raw[28+n:]
 def read(i):
  a=g['accessors'][i];v=g['bufferViews'][a['bufferView']];return np.frombuffer(blob,dtype={5126:'<f4',5123:'<u2',5125:'<u4'}[a['componentType']],count=a['count']*{'SCALAR':1,'VEC2':2,'VEC3':3,'VEC4':4}[a['type']],offset=v.get('byteOffset',0)+a.get('byteOffset',0)).reshape(a['count'],-1).astype(float)
 return g,blob,read
sg,sb,read=parse(B/'source-ownership-v20/phase-00.glb');positions=[];targets=[[]for _ in range(13)];faces=[];offset=0
for pi in [0,3]:
 # The source front extension is selected by material identity, not primitive ordering.
 p=next(p for p in sg['meshes'][0]['primitives']if p['material']==(0 if pi==0 else 5));v=read(p['attributes']['POSITION']);positions.append(v);faces.append(read(p['indices']).astype(int).reshape(-1,3)+offset);offset+=len(v)
 for i,t in enumerate(p['targets']):targets[i].append(read(t['POSITION']))
base=np.concatenate(positions);morphs=np.stack([np.concatenate(t)for t in targets]);faces=np.concatenate(faces);signature=np.c_[base,*list(morphs)].astype('<f4');_,indices,inverse=np.unique(signature,axis=0,return_index=True,return_inverse=True);base=base[indices];morphs=morphs[:,indices];faces=inverse[faces];edges={}
for t in faces:
 for u,v in zip(t,np.roll(t,-1)):edges.setdefault(tuple(sorted((int(u),int(v)))),[]).append((int(u),int(v)))
nonmanifold=[{'edge':list(k),'count':len(v)}for k,v in edges.items()if len(v)>2];assert not nonmanifold,nonmanifold[:5]
# Geometric corner coincidence is not a shared physical face. Split disconnected face fans before closure.
edge_faces={};incident={}
for fi,t in enumerate(faces):
 for v in t:incident.setdefault(int(v),[]).append(fi)
 for u,v in zip(t,np.roll(t,-1)):edge_faces.setdefault(tuple(sorted((int(u),int(v)))),[]).append(fi)
pristine_faces=faces.copy();extra=[];fan_splits=0
for v,fids in incident.items():
 remaining=set(fids);components=[]
 while remaining:
  seed=remaining.pop();stack=[seed];part=[seed]
  while stack:
   fi=stack.pop()
   for u in pristine_faces[fi]:
    if u==v:continue
    for other in edge_faces[tuple(sorted((v,int(u))))]:
     if other in remaining:remaining.remove(other);stack.append(other);part.append(other)
  components.append(part)
 for part in components[1:]:
  newv=len(base)+len(extra);extra.append(v);fan_splits+=1
  for fi in part:faces[fi,faces[fi]==v]=newv
if extra:base=np.r_[base,base[extra]];morphs=np.concatenate([morphs,morphs[:,extra]],axis=1)
edges={}
for t in faces:
 for u,v in zip(t,np.roll(t,-1)):edges.setdefault(tuple(sorted((int(u),int(v)))),[]).append((int(u),int(v)))
boundary=[v[0]for v in edges.values()if len(v)==1];N=len(base);bodybase=np.r_[base+ray*shift,base+ray*(shift-thickness)];bodymorph=np.concatenate([morphs,morphs],axis=1);closed=np.r_[faces,faces[:,::-1]+N,np.array([[v,u,u+N]for u,v in boundary]),np.array([[v,u+N,v+N]for u,v in boundary])].astype('<u4');edgecounts={}
for t in closed:
 for u,v in zip(t,np.roll(t,-1)):key=tuple(sorted((int(u),int(v))));edgecounts[key]=edgecounts.get(key,0)+1
assert all(c==2 for c in edgecounts.values()),nonmanifold[:5]
# Texture ownership follows the independent native sprite. Static source artwork stays on original fixed support.
background=np.array(Image.open(B/'independent-native-context-v1/resources/df7939d17d06ef4a9a930aeefafb8c9571b9bfc5dd982c2b39f4c04b0e2b58d2.png').convert('RGBA'))[659:1016,594:962];receiver=background.copy();receiver[:,:,3]=np.where(base_owner//100000==0,base_rgba[:,:,3],0);receiver[143,97]=background[143,97];Image.fromarray(receiver).save(O/'fixed-receiver-art.png')
def project(pos):
 w=(np.c_[pos,np.ones(len(pos))]@W.T)[:,:3];return np.c_[(w[:,0]-594)/368,(w[:,2]*math.sin(angle)-w[:,1]*math.cos(angle)-659)/357]
def normals(pos,tri):
 n=np.zeros_like(pos);t=pos[tri];f=np.cross(t[:,1]-t[:,0],t[:,2]-t[:,0]);
 for k in range(3):np.add.at(n,tri[:,k],f)
 length=np.linalg.norm(n,axis=1);assert np.all(length>0);return n/length[:,None]
body_norm=normals(bodybase,closed);body_dn=np.stack([normals(bodybase+d,closed)-body_norm for d in bodymorph]);rows=[]
for phase in range(14):
 g,blob,_=parse(B/f'source-ownership-v20/phase-{phase:02}.glb');data=bytearray(blob)
 def append(payload):
  data.extend(b'\0'*((-len(data))%4));off=len(data);data.extend(payload);vi=len(g['bufferViews']);g['bufferViews'].append({'buffer':0,'byteOffset':off,'byteLength':len(payload)});return vi
 def accessor(values,kind='VEC3',component=5126):
  a=np.asarray(values,dtype='<f4'if component==5126 else'<u4');ai=len(g['accessors']);g['accessors'].append({'bufferView':append(a.tobytes()),'componentType':component,'count':len(a),'type':kind});return ai
 def material(im,name):
  stream=io.BytesIO();Image.fromarray(im).save(stream,format='PNG');ii=len(g['images']);g['images'].append({'bufferView':append(stream.getvalue()),'mimeType':'image/png'});si=len(g['samplers']);g['samplers'].append({'magFilter':9728,'minFilter':9728,'wrapS':33071,'wrapT':33071});ti=len(g['textures']);g['textures'].append({'source':ii,'sampler':si});mi=len(g['materials']);m=copy.deepcopy(g['materials'][0]);m['name']=name;m['pbrMetallicRoughness']['baseColorTexture']={'index':ti};m['emissiveTexture']={'index':ti};g['materials'].append(m);return mi
 native=np.array(Image.open(B/f'review-v1/native-{phase:02}.png'));body={'attributes':{'POSITION':accessor(bodybase),'NORMAL':accessor(body_norm),'COLOR_0':accessor(np.ones_like(bodybase)),'TEXCOORD_0':accessor(project(bodybase+(bodymorph[phase-1]if phase else 0)),'VEC2')},'indices':accessor(closed.reshape(-1,1),'SCALAR',5125),'material':material(native,'Independent source1 moving foliage body'),'targets':[{'POSITION':accessor(d),'NORMAL':accessor(n)}for d,n in zip(bodymorph,body_dn)]};g['meshes'][0]['primitives']=[body]
 core=[]
 for p in original['meshes'][0]['primitives']:
  q={'attributes':{},'indices':accessor(oldacc(p['indices']).astype(int).reshape(-1,1),'SCALAR',5125),'material':p['material']}
  for key,ref in p['attributes'].items():
   values=oldacc(ref).astype(float)
   if p['material']==0 and key=='POSITION':values[6007,0]-=.75
   q['attributes'][key]=accessor(values,original['accessors'][ref]['type'])
  if p['material']==0:
   pos=oldacc(p['attributes']['POSITION']).astype(float);pos[6007,0]-=.75;q['attributes']['TEXCOORD_0']=accessor(project(pos),'VEC2');q['material']=material(receiver,'Original fixed crown source background')
  core.append(q)
 mesh=len(g['meshes']);g['meshes'].append({'primitives':core});node=len(g['nodes']);record={k:copy.deepcopy(v)for k,v in g['nodes'][0].items()if k not in ['mesh','weights','children']};record.update({'name':'Original fixed crown receiver','mesh':mesh});g['nodes'].append(record);parents=[n for n in g['nodes']if 0 in n.get('children',[])]
 if parents:
  assert len(parents)==1;parents[0]['children'].append(node)
 else:
  for scene in g['scenes']:
   if 0 in scene.get('nodes',[]):scene['nodes'].append(node)
 g['buffers'][0]['byteLength']=len(data);data.extend(b'\0'*((-len(data))%4));j=json.dumps(g,separators=(',',':')).encode();j+=b' '*((-len(j))%4);out=struct.pack('<III',0x46546c67,2,28+len(j)+len(data))+struct.pack('<II',len(j),0x4e4f534a)+j+struct.pack('<II',len(data),0x004e4942)+data;(O/f'phase-{phase:02}.glb').write_bytes(out);rows.append({'phase':phase,'sha256':hashlib.sha256(out).hexdigest(),'source_node':0,'static_receiver_node':node,'owner_material':body['material'],'receiver_front_material':core[0]['material']})
(O/'construction.json').write_text(json.dumps({'status':'PRIVATE_COHERENT_REGROUPING_REQUIRES_FULL_SCOPE_CONTACT_AND_VISUAL_REVIEW','source_body_ray_translation':shift,'paired_surface_depth':thickness,'source_body_vertices':len(bodybase),'source_body_triangles':len(closed),'closed_edge_incidence_two':True,'disconnected_corner_fans_split':fan_splits,'base_projection_preserved':True,'source_mask':'Exact independent perphase native RGBA, unchanged dimensions and alpha','fixed_crown':'Original three crown primitive geometries at phase0; wood unchanged. Static front artwork is independently decoded native background on original observed support. One disclosed0.75unit corner extension for97,143.','limits':['New inferred body grouping/translation/back appearance requires explicit geometry and appearance review','Whole source body is regrouped, not only error-selected grid cards','Outside original scope differences must be classified; no comparator waiver','Source camera is unchanged; oblique context and contact checks are still required'],'phases':rows},indent=2)+'\n');print('Saved14 coherent bodies',len(bodybase),len(closed))
