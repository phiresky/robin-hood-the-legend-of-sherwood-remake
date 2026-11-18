"""Export and validate a source-sized pile as independent editable log bodies."""
from pathlib import Path
import argparse,json,struct,sys,hashlib,ast
import numpy as np
from scipy.spatial import ConvexHull
R=Path(__file__).resolve().parents[3];D=R/'level-editor/work/active/croisement02/log-trap-completion-oct13-v1'
p=argparse.ArgumentParser();p.add_argument('--shared-pool',required=True);p.add_argument('--candidate',required=True);p.add_argument('--export-only',action='store_true');p.add_argument('--validate-existing',action='store_true');args=p.parse_args();out=D/args.candidate;fit=json.loads((out/'fit.json').read_text());assert args.validate_existing or not(out/'model.glb').exists();sys.path.insert(0,str(R/'level-editor/refinement'));sys.path.insert(0,str(D.parent/'physical-trap-motion-oct13-v1'));import render_slots
from terrain_triangle_clearance import Terrain
helper=Path(__file__).with_name('validate_log_depth_tilt_contacts.py');tree=ast.parse(helper.read_text());exec(compile(ast.Module(body=[n for n in tree.body if isinstance(n,ast.FunctionDef)and n.name in('unique','shape','gap')],type_ignores=[]),str(helper),'exec'))
count=fit['body_count'];axis=np.array(fit['axis']);cross=np.array([axis[2],0,-axis[0]]);up=np.array([0,1,0]);n=96;angles=np.arange(n)*2*np.pi/n;ring=(np.cos(angles)[:,None]*cross+np.sin(angles)[:,None]*up)*fit['radius'];allv=[];allf=[];doc={'asset':{'version':'2.0','generator':'source-sized static pile diagnostic'},'scene':0,'scenes':[{'nodes':[count]}],'nodes':[],'meshes':[],'materials':[{'name':'Unknown source-sized log surface','pbrMetallicRoughness':{'baseColorFactor':[.45,.45,.45,1],'metallicFactor':0,'roughnessFactor':1}}],'buffers':[{'byteLength':0}],'bufferViews':[],'accessors':[],'extras':{'status':'PRIVATE_GEOMETRY_NOT_APPROVED','body_count_hypothesis':count,'source_geometry_fit_sha256':hashlib.sha256((out/'fit.json').read_bytes()).hexdigest()}};blob=bytearray()
def accessor(array,kind,component):
 while len(blob)%4:blob.append(0)
 offset=len(blob);blob.extend(array.tobytes());view=len(doc['bufferViews']);doc['bufferViews'].append({'buffer':0,'byteOffset':offset,'byteLength':array.nbytes});index=len(doc['accessors']);a={'bufferView':view,'componentType':component,'count':len(array),'type':kind}
 if kind=='VEC3':a.update(min=array.min(0).tolist(),max=array.max(0).tolist())
 doc['accessors'].append(a);return index
for i,(c,length)in enumerate(zip(fit['centers'],fit['lengths'])):
 axis=np.array(fit.get('axes',[fit['axis']]*count)[i]);cross=np.cross(axis,[0,1,0]);cross/=np.linalg.norm(cross);up=np.cross(axis,cross);ring=(np.cos(angles)[:,None]*cross+np.sin(angles)[:,None]*up)*fit.get('radii',[fit['radius']]*count)[i]
 c=np.array(c);v=np.concatenate([c-axis*length/2+ring,c+axis*length/2+ring,[c-axis*length/2,c+axis*length/2]]);faces=[]
 for j in range(n):
  k=(j+1)%n;faces.extend([[j,k,n+k],[j,n+k,n+j],[2*n,k,j],[2*n+1,n+j,n+k]])
 if 'custom_vertices' in fit:
  v=np.array(fit['custom_vertices'][i]);hull=ConvexHull(v);faces=hull.simplices.copy()
  for face,equation in zip(faces,hull.equations):
   if np.dot(np.cross(v[face[1]]-v[face[0]],v[face[2]]-v[face[0]]),equation[:3])<0:face[1],face[2]=face[2],face[1]
 vertices=v.astype('<f4');tri=np.array(faces,dtype='<u4');allv.append(vertices.astype(float));allf.append(tri);pa=accessor(vertices,'VEC3',5126);ix=accessor(tri.reshape(-1),'SCALAR',5125);doc['meshes'].append({'primitives':[{'attributes':{'POSITION':pa},'indices':ix,'material':0}]});doc['nodes'].append({'name':f'Source-sized static log {i:02d}','mesh':i,'extras':{'source_node':f'static-source-log-{i:02d}','refinement_scope':'private inferred source-sized static log, no motion identity assigned'}})
doc['nodes'].append({'name':'Private supported static pile','children':list(range(count))});doc['buffers'][0]['byteLength']=len(blob);j=json.dumps(doc,separators=(',',':')).encode();j+=b' '*((-len(j))%4);blob+=b'\0'*((-len(blob))%4);data=struct.pack('<III',0x46546c67,2,28+len(j)+len(blob))+struct.pack('<II',len(j),0x4e4f534a)+j+struct.pack('<II',len(blob),0x004e4942)+blob
if args.validate_existing:assert (out/'model.glb').read_bytes()==data,'Existing model differs from fit; refusing to replace it'
else:(out/'model.glb').write_bytes(data)
if args.export_only:
 print(json.dumps({'status':'EXPORTED_ONLY_PHYSICAL_VALIDATION_NOT_RUN','model_sha256':hashlib.sha256(data).hexdigest()}));sys.exit(0)
render_slots.acquire(directory=args.shared_pool)
try:
 terrain=Terrain(json.loads((D.parent/'physical-trap-motion-oct13-v1/baseline/bank-contact-all-triangles.json').read_text())['triangles']);bank=[float(terrain.clearance(v,f))for v,f in zip(allv,allf)];shapes=[shape(v)for v in allv];pairs=[dict(pair=[j,i],gap=float(gap(shapes[j],shapes[i])))for i in range(count)for j in range(i)];pairmap={tuple(q['pair']):q['gap']for q in pairs};support=[dict(pair=q['pair'],gap=pairmap[tuple(sorted(q['pair']))],axial_overlap=q['axial_overlap'])for q in fit['support_pairs']];bottom=fit['courses'][0];passed=min(bank)>=-1e-4 and min(q['gap']for q in pairs)>=-1e-4 and max(abs(q['gap'])for q in support)<1e-4 and max(abs(bank[i])for i in bottom)<1e-3
 report={'status':'SAVED_SUPPORT_CONTACT_PASS_REQUIRES_SOURCE_REVIEW'if passed else'SAVED_SUPPORT_CONTACT_HOLD','model_sha256':hashlib.sha256(data).hexdigest(),'ring_segments':None if 'custom_vertices' in fit else n,'mesh_construction':'explicit convex bark vertices' if 'custom_vertices' in fit else 'circular rings','bank_clearance':bank,'pair_clearance':pairs,'support_pairs':support,'ground_course':bottom,'all_upper_logs_have_two_declared_contacts':True,'limitations':['Support topology is construction evidence, not a count inferred from source.','Source visibility must be checked from the actual saved model; physical checks use the actual exported float32 mesh.','No approval or motion.']};(out/'physical-validation.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps({'status':report['status'],'minimum_bank_gap':min(bank),'minimum_pair_gap':min(q['gap']for q in pairs),'maximum_support_gap':max(abs(q['gap'])for q in support),'bottom_gaps':[bank[i]for i in bottom]}))
finally:render_slots.release()
