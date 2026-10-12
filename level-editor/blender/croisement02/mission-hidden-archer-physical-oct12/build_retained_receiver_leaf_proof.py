"""Closed bounded source fragments over an unchanged receiver; private geometry proof."""
from pathlib import Path
import copy, hashlib, json, struct
import numpy as np
ROOT=Path(__file__).resolve().parents[4]
INPUT=ROOT/'level-editor/work/active/croisement02/temporal-v3-diagnostic-input/input'
OUT=ROOT/'level-editor/work/active/croisement02/retained-receiver-leaf-proof-v1'
DIMS={'SCALAR':1,'VEC2':2,'VEC3':3,'VEC4':4}
TYPES={5126:'<f4',5125:'<u4',5123:'<u2',5121:'u1'}
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def load(p):
 raw=p.read_bytes();n=struct.unpack_from('<I',raw,12)[0];return json.loads(raw[20:20+n]),raw[28+n:]
def arr(d,b,i):
 a=d['accessors'][i];v=d['bufferViews'][a['bufferView']];assert 'byteStride'not in v
 return np.frombuffer(b,dtype=TYPES[a['componentType']],count=a['count']*DIMS[a['type']],offset=v.get('byteOffset',0)+a.get('byteOffset',0)).reshape(a['count'],-1)
def color(d,b,p,ids):
 a=d['accessors'][p['attributes']['COLOR_0']];v=arr(d,b,p['attributes']['COLOR_0'])[ids].astype(float)
 if a.get('normalized'):v/=255 if a['componentType']==5121 else 65535
 return v

def main():
 OUT.mkdir();original=INPUT/'untouched-bounded-comparator.glb';original_sha=sha(original);d,b=load(original)
 front,back=d['meshes'][0]['primitives'];W=np.array(d['nodes'][0]['matrix']).reshape(4,4).T;linear=W[:3,:3]
 def world(p):return (np.c_[p,np.ones(len(p))]@W.T)[:,:3]
 fi=arr(d,b,front['indices']).reshape(-1,3);bi=arr(d,b,back['indices']).reshape(-1,3)
 fp=world(arr(d,b,front['attributes']['POSITION']));bp=world(arr(d,b,back['attributes']['POSITION']))
 fu=arr(d,b,front['attributes']['TEXCOORD_0']);bu=arr(d,b,back['attributes']['TEXCOORD_0'])
 pairing=[]
 for ids in fi:
  candidates=[]
  for bids in bi:
   distance=np.linalg.norm(fu[ids,None,:]-bu[bids][None,:,:],axis=2);match=distance.argmin(axis=1)
   if distance.min(axis=1).max()<1e-6 and len(set(match))==3:
    candidates.append((np.linalg.norm(fp[ids]-bp[bids[match]],axis=1).mean(),bids[match]))
  assert candidates;pairing.append(min(candidates,key=lambda x:x[0])[1])
 fids=fi.ravel();bids=np.array(pairing).ravel();F=fp[fids];B=bp[bids]
 fm=[arr(d,b,t['POSITION'])[fids]@linear.T for t in front['targets']]
 bm=[arr(d,b,t['POSITION'])[bids]@linear.T for t in back['targets']]
 animation=d['animations'][0];channel=animation['channels'][0];sampler=animation['samplers'][channel['sampler']]
 times=arr(d,b,sampler['input']).reshape(-1);weights=arr(d,b,sampler['output']).reshape(len(times),-1)
 ray=np.array([0,np.sin(np.deg2rad(35)),np.cos(np.deg2rad(35))]);thickness=[]
 for ws in weights[:-1]:
  f=F+sum(m*w for m,w in zip(fm,ws));backpoints=B+sum(m*w for m,w in zip(bm,ws));thickness.extend((f-backpoints)@ray)
 assert min(thickness)>0
 # Translate a shell by two measured shell thicknesses: its back clears the retained front by one thickness.
 separation=2*max(thickness);shift=ray*separation
 edges={}
 def key(i):return tuple(np.round(np.r_[F[i],B[i]],5))
 for off in range(0,len(F),3):
  for a,c in [(off,off+1),(off+1,off+2),(off+2,off)]:edges.setdefault(tuple(sorted([key(a),key(c)])),[]).append((a,c))
 assert all(len(v)<=2 for v in edges.values())
 boundary=[v[0] for v in edges.values()if len(v)==1]
 back_order=np.arange(len(F)).reshape(-1,3)[:,[0,2,1]].ravel()
 wall_sources=[]
 for a,c in boundary:wall_sources.extend([(0,a),(1,c),(0,c),(0,a),(1,a),(1,c)])
 walls=np.array([(B if side else F)[i]+shift for side,i in wall_sources])
 wall_morph=[np.array([(bm[j]if side else fm[j])[i]for side,i in wall_sources])for j in range(len(fm))]
 wall_uv=np.array([bu[bids[i]]for side,i in wall_sources]);wall_colors=np.array([color(d,b,back,np.array([bids[i]]))[0]for side,i in wall_sources])
 rows=[]
 for frame in range(14):
  source_doc,source_bin=load(INPUT/f'temporal-native-materials-v3/frame-{frame:02}.glb')
  out={'asset':{'version':'2.0','generator':'bounded closed source fragments with retained receiver'},'scene':0,'scenes':[{'nodes':[0,1]}],'nodes':[],'meshes':[],'materials':[],'textures':[],'images':[],'samplers':[],'bufferViews':[],'accessors':[],'buffers':[{}]};binary=bytearray()
  def blob(value):
   binary.extend(b'\0'*((-len(binary))%4));start=len(binary);binary.extend(value);out['bufferViews'].append({'buffer':0,'byteOffset':start,'byteLength':len(value)});return len(out['bufferViews'])-1
  def values(v,kind):
   v=np.asarray(v,dtype='<f4').reshape(-1,DIMS[kind]);a={'bufferView':blob(v.tobytes()),'componentType':5126,'count':len(v),'type':kind}
   if kind=='VEC3':a.update(min=v.min(0).tolist(),max=v.max(0).tolist())
   out['accessors'].append(a);return len(out['accessors'])-1
  def material(doc,buf,index):
   result=copy.deepcopy(doc['materials'][index]);texture_cache={}
   for field in [result.get('pbrMetallicRoughness',{}).get('baseColorTexture'),result.get('emissiveTexture')]:
    if field is None:continue
    original_index=field['index']
    if original_index not in texture_cache:
     tx=copy.deepcopy(doc['textures'][original_index]);im=doc['images'][tx['source']];view=doc['bufferViews'][im['bufferView']]
     out['images'].append({'bufferView':blob(buf[view.get('byteOffset',0):view.get('byteOffset',0)+view['byteLength']]),'mimeType':im['mimeType']});tx['source']=len(out['images'])-1
     if 'sampler'in tx:out['samplers'].append(copy.deepcopy(doc['samplers'][tx['sampler']]));tx['sampler']=len(out['samplers'])-1
     out['textures'].append(tx);texture_cache[original_index]=len(out['textures'])-1
    field['index']=texture_cache[original_index]
   out['materials'].append(result);return len(out['materials'])-1
  observed=material(d,b,front['material']);inferred=material(d,b,back['material']);native=material(source_doc,source_bin,source_doc['meshes'][0]['primitives'][0]['material'])
  def primitive(pos,uv,colors,morphs,mat):
   triangles=pos.reshape(-1,3,3);norm=np.cross(triangles[:,1]-triangles[:,0],triangles[:,2]-triangles[:,0]);assert (np.linalg.norm(norm,axis=1)>0).all();norm/=np.linalg.norm(norm,axis=1)[:,None]
   return {'mode':4,'material':mat,'attributes':{'POSITION':values(pos,'VEC3'),'NORMAL':values(np.repeat(norm,3,axis=0),'VEC3'),'TEXCOORD_0':values(uv,'VEC2'),'COLOR_0':values(colors,'VEC4'if colors.shape[1]==4 else'VEC3')},'targets':[{'POSITION':values(m,'VEC3')}for m in morphs]}
  posed=F+shift+sum(m*w for m,w in zip(fm,weights[frame]));uv=np.c_[posed[:,0],posed[:,2]*ray[1]-posed[:,1]*ray[2]]/[1792,1152]
  owner=[primitive(F+shift,uv,color(d,b,front,fids),fm,native),primitive((B+shift)[back_order],bu[bids][back_order],color(d,b,back,bids)[back_order],[m[back_order]for m in bm],inferred),primitive(walls,wall_uv,wall_colors,wall_morph,inferred)]
  # Copy each retained accessor byte-for-byte, retaining normalization and node transform.
  imported={}
  def original_accessor(i):
   if i not in imported:
    a=copy.deepcopy(d['accessors'][i]);view=d['bufferViews'][a['bufferView']];assert 'byteStride'not in view
    a['bufferView']=blob(b[view.get('byteOffset',0):view.get('byteOffset',0)+view['byteLength']]);out['accessors'].append(a);imported[i]=len(out['accessors'])-1
   return imported[i]
  receiver=[]
  for p,mat in [(front,observed),(back,inferred)]:
   r=copy.deepcopy(p);r['material']=mat;r['indices']=original_accessor(p['indices']);r['attributes']={name:original_accessor(i)for name,i in p['attributes'].items()};r['targets']=[{name:original_accessor(i)for name,i in t.items()}for t in p['targets']];receiver.append(r)
  out['meshes']=[{'primitives':owner,'weights':d['meshes'][0]['weights']},{'primitives':receiver,'weights':d['meshes'][0]['weights']}]
  out['nodes']=[{'name':'Bounded source-owned curved leaf fragments','mesh':0,'extras':{'source_role':'source-owner','inferred_separation':separation}},dict(copy.deepcopy(d['nodes'][0]),name='Exact retained original receiver',mesh=1,extras={'source_role':'static-receiver'})]
  ins=values(times[:,None],'SCALAR');outs=values(weights.reshape(-1,1),'SCALAR');out['animations']=[{'name':animation['name'],'samplers':[{'input':ins,'output':outs,'interpolation':'STEP'}],'channels':[{'sampler':0,'target':{'node':node,'path':'weights'}}for node in [0,1]]}]
  binary.extend(b'\0'*((-len(binary))%4));out['buffers'][0]['byteLength']=len(binary);payload=json.dumps(out,separators=(',',':')).encode();payload+=b' '*((-len(payload))%4);target=OUT/f'frame-{frame:02}.glb';target.write_bytes(struct.pack('<III',0x46546c67,2,28+len(payload)+len(binary))+struct.pack('<II',len(payload),0x4e4f534a)+payload+struct.pack('<II',len(binary),0x004e4942)+binary)
  rows.append({'frame':frame,'model':str(target),'sha256':sha(target),'clip_time_seconds':float(times[frame]),'native_front_material_source_sha256':sha(INPUT/f'temporal-native-materials-v3/frame-{frame:02}.glb'),'receiver_accessors_byte_exact':len(imported),'source_owner_front_triangles':len(fi),'source_owner_wall_triangles':len(walls)//3})
 assert sha(original)==original_sha
 report={'status':'FRESH_BOUNDED_INFERRED_GEOMETRY_REQUIRES_CPU_TOPOLOGY_AND_ROOT_REVIEW','source':{'path':str(original),'sha256':original_sha},'frames':rows,'paired_shell_thickness_range': [min(thickness),max(thickness)],'inferred_separation':separation,'camera_ray':ray.tolist(),'source_projection_shift':[0,0],'construction':'Inherited bounded curved source surfaces and their paired backs, closed at physical boundary edges. Entire unchanged original receiver retained. Separation is two measured shell thicknesses, providing one shell-thickness clearance at corresponding source points. No whole-crown transfer, pixel microprisms, plane replacement or alpha modification.','limits':['Closest-point/intersection clearance across different source layers not yet proven.','Owner ground depth intentionally changes; original depth comparison remains diagnostic, not PASS.','New geometry and role assignment require actual14pose source/receiver/contributor capture and root review.']}
 (OUT/'construction.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps({'out':str(OUT),'models':14,'separation':separation,'thickness':report['paired_shell_thickness_range']}))
if __name__=='__main__':main()
