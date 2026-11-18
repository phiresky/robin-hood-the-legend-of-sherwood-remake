"""Save corrected source-rim shared rigid motion with ground contact."""
import argparse,hashlib,json,struct,sys
import numpy as np
from scipy.spatial import ConvexHull
from scipy.spatial.transform import Rotation,Slerp
from cart_motion_glb_survey import OUT,ROOT,load
from cart_panel_source_occlusion import BASIS

def main():
 parser=argparse.ArgumentParser();parser.add_argument('--pool',required=True);parser.add_argument('--fit-folder',default='corrected-rim-curve-hub-fit-v2');parser.add_argument('--dest-folder',default='corrected-rim-shared-body-candidate-v2');args=parser.parse_args();sys.path.insert(0,str(ROOT/'level-editor/refinement'));from render_slots import acquire;acquire(directory=args.pool)
 root=OUT/'south-cart';source=root/'canopy-structural-cut-v4';cm=json.loads((source/'manifest.json').read_text());fit=json.loads((root/args.fit_folder/'report.json').read_text());assert cm['model_sha256']==fit['source_model_sha256'];assert fit['complete_73_to_87'];late=json.loads((root/'panel-led-rest-candidate-v2/manifest.json').read_text());assert fit['pivot']==late['pivot'];fit['parts']=late['parts'];fit['keys']=[dict(native_frame=r['native_frame'],rotation=r['rotation'],translation=(BASIS.T@np.r_[r['projected_pivot'],0.]).tolist())for r in fit['rows']]+late['keys'];pivot=np.array(fit['pivot']);parts=fit['parts'];raw=(source/'candidate.glb').read_bytes();assert hashlib.sha256(raw).hexdigest()==cm['model_sha256'];size=struct.unpack_from('<I',raw,12)[0];doc=json.loads(raw[20:20+size]);binary=bytearray(raw[28+size:]);prefix=bytes(binary);objects=load(dict(model=str((source/'candidate.glb').resolve()),model_sha256=cm['model_sha256'],position=cm['position']));v=np.unique(np.concatenate([v for n,v,f in objects if n in parts]),axis=0);vertices=v[ConvexHull(v).vertices]-pivot;rows=fit['keys']
 for row in rows:
  pos=np.array(row['translation']);low=float((Rotation.from_quat(row['rotation']).apply(vertices)+pos)[:,1].min());row['translation']=(pos-BASIS[2]*low/BASIS[2,1]).tolist()
 times=np.array([(r['native_frame']-73)/25 for r in rows]);rot=Slerp(times,Rotation.from_quat([r['rotation']for r in rows]));nativepos=np.array([r['translation']for r in rows]);subtimes=np.linspace(times[0],times[-1],(len(rows)-1)*64+1);translations=[]
 for t in subtimes:
  pos=np.array([np.interp(t,times,nativepos[:,j])for j in range(3)]);low=float((rot(t).apply(vertices)+pos)[:,1].min());pos-=BASIS[2]*low/BASIS[2,1];translations.append(pos)
 for refinement in range(12):
  additions=[]
  for index,(a,b)in enumerate(zip(subtimes[:-1],subtimes[1:])):
   for fraction in [.25,.5,.75]:
    t=a+(b-a)*fraction;interpolated=np.array(translations[index])*(1-fraction)+np.array(translations[index+1])*fraction;low=float((rot(t).apply(vertices)+interpolated)[:,1].min())
    if low>.002 or low<-.0004:additions.append(t)
  if not additions:break
  subtimes=np.unique(np.r_[subtimes,additions]);translations=[]
  for t in subtimes:
   pos=np.array([np.interp(t,times,nativepos[:,j])for j in range(3)]);low=float((rot(t).apply(vertices)+pos)[:,1].min());pos-=BASIS[2]*low/BASIS[2,1];translations.append(pos)
 else:raise RuntimeError('Support interpolation did not converge')
 selected=[i for i,node in enumerate(doc['nodes'])if node.get('name')in parts];assert len(selected)==len(parts)==24;rootnode=doc['scenes'][0]['nodes'][0];rig=len(doc['nodes']);clip='Cart corrected source rim shared body';doc['nodes'].append(dict(name=clip,translation=pivot.tolist(),children=selected));doc['nodes'][rootnode]['children']=[rig]
 for i in selected:doc['nodes'][i]['translation']=(-pivot).tolist()
 def acc(values,kind):
  while len(binary)%4:binary.append(0)
  a=np.array(values,dtype='<f4');idx=len(doc['bufferViews']);doc['bufferViews'].append(dict(buffer=0,byteOffset=len(binary),byteLength=a.nbytes));binary.extend(a.tobytes());index=len(doc['accessors']);item=dict(bufferView=idx,componentType=5126,count=len(a),type=kind)
  if kind=='SCALAR':item.update(min=[float(a.min())],max=[float(a.max())])
  doc['accessors'].append(item);return index
 st=acc(subtimes[:,None],'SCALAR');sp=acc(translations,'VEC3');rt=acc(times[:,None],'SCALAR');rq=acc([r['rotation']for r in rows],'VEC4');doc['animations']=[dict(name=clip,samplers=[dict(input=st,output=sp,interpolation='LINEAR'),dict(input=rt,output=rq,interpolation='LINEAR')],channels=[dict(sampler=0,target=dict(node=rig,path='translation')),dict(sampler=1,target=dict(node=rig,path='rotation'))])];keep=selected+[rootnode,rig];remap={old:new for new,old in enumerate(keep)};doc['nodes']=[doc['nodes'][i]for i in keep]
 for node in doc['nodes']:
  if 'children'in node:node['children']=[remap[i]for i in node['children']]
 for scene in doc['scenes']:scene['nodes']=[remap[i]for i in scene['nodes']]
 for channel in doc['animations'][0]['channels']:channel['target']['node']=remap[channel['target']['node']]
 doc['buffers'][0]['byteLength']=len(binary);encoded=json.dumps(doc,separators=(',',':')).encode();encoded+=b' '*(-len(encoded)%4);binary+=b'\0'*(-len(binary)%4);assert binary[:len(prefix)]==prefix;result=struct.pack('<III',0x46546c67,2,28+len(encoded)+len(binary))+struct.pack('<II',len(encoded),0x4e4f534a)+encoded+struct.pack('<II',len(binary),0x004e4942)+binary;dest=root/args.dest_folder;dest.mkdir(exist_ok=False);(dest/'candidate.glb').write_bytes(result);keys=[dict(native_frame=r['native_frame'],local_tick=r['native_frame']-73,translation=r['translation'],rotation=r['rotation'])for r in rows];manifest=dict(status='PRIVATE corrected source-rim shared-body73–99 motion; full source review pending',model_sha256=hashlib.sha256(result).hexdigest(),source_model_sha256=cm['model_sha256'],position=cm['position'],parts=parts,pivot=pivot.tolist(),clip=clip,keys=keys,source_mesh_texture_bytes_unchanged=True,corrected_source_curves_sha256=fit['corrected_source_curves_sha256'],late_model_sha256=late['model_sha256'],wheel_arc_observations_sha256=fit.get('wheel_arc_observations_sha256'),translation_keys=len(subtimes),limits=['Native73–99 only; pre73 transition and the complete source silhouette remain unresolved.','Canopy V4 geometry remains pending approval; no dependent texture generation or canonical integration.','24 parts share one rigid transform, preserving relative geometry and existing carpentry joins.','Six other cart parts and the moving cask are excluded.','Corrected native rim curves constrain73–87; no persistent material-corner correspondence assumed. Late88–99 rotations and source geometry retained. Shared whole-body ground contact moves all24parts together and never separates panel/canopy.']);(dest/'manifest.json').write_text(json.dumps(manifest,indent=2)+'\n')
 # Audit the quantized saved arrays, including quarter points of each translation interval.
 def read(index,width):
  a=doc['accessors'][index];view=doc['bufferViews'][a['bufferView']];return np.frombuffer(binary,'<f4',a['count']*width,view['byteOffset']).reshape(-1,width).astype(float)
 ts=read(st,1)[:,0];positions=read(sp,3);rotq=Slerp(read(rt,1)[:,0],Rotation.from_quat(read(rq,4)));minimum=np.inf;maximum=-np.inf;count=0
 for a,b in zip(ts[:-1],ts[1:]):
  for t in np.linspace(a,b,5):
   t=float(np.clip(t,rotq.times[0],rotq.times[-1]));pos=np.array([np.interp(t,ts,positions[:,j])for j in range(3)]);y=float((rotq(t).apply(vertices)+pos)[:,1].min());minimum=min(minimum,y);maximum=max(maximum,y);count+=1
 report=dict(model_sha256=manifest['model_sha256'],sample_count=count,minimum_y=minimum,maximum_y=maximum,pass_support=minimum>=-.001 and maximum<=.005,shared_rigid_parts=len(parts),endpoint_relative_geometry_unchanged=True,original_binary_prefix_preserved=True,limits=['Finite sampled support, not a mathematical continuous-ground certificate.','Relative surface intersections are invariant under the one shared rigid transform; baseline joints are retained, not claimed absent.','Whole cart, cask and entry transition remain outside scope.']);(dest/'saved-support-audit.json').write_text(json.dumps(report,indent=2)+'\n');print(report,flush=True)
if __name__=='__main__':main()
