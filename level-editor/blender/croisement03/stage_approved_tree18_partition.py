"""Partition an approved model into unchanged static and native-clock scene branches."""
import argparse,copy,hashlib,json,re,struct
from pathlib import Path
p=argparse.ArgumentParser();p.add_argument('workspace',type=Path);p.add_argument('transfer',type=Path);p.add_argument('contracts',type=Path);p.add_argument('approval',type=Path);p.add_argument('manifest',type=Path);p.add_argument('output',type=Path);a=p.parse_args();o=a.output;assert not o.exists();sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest();model=a.workspace/'tree18-generated-projection-private-v5/model.glb';approved=json.loads(a.approval.read_text());frozen=json.loads(a.manifest.read_text());assert approved['status']=='approved'and sha(a.manifest)==approved['manifest_sha256'];assert frozen['source_pins'][str(model.resolve())]==sha(model);raw=model.read_bytes();size=struct.unpack_from('<I',raw,12)[0];doc=json.loads(raw[20:20+size]);tail=raw[20+size:];assert len(doc['animations'])==1
phase={i for i,n in enumerate(doc['nodes'])if re.fullmatch(r'tree18-source-phase-\d{2}',n.get('name',''))};assert len(phase)==14
channels=doc['animations'][0]['channels'];assert {x['target']['node']for x in channels}==phase;assert all(x['target']['path']=='scale'for x in channels)
def descendants(i):
 result={i}
 for c in doc['nodes'][i].get('children',[]):result|=descendants(c)
 return result
reachable=set().union(*(descendants(i)for i in doc['scenes'][doc.get('scene',0)]['nodes']));animated=set().union(*(descendants(i)for i in phase));mesh_nodes={i for i in reachable if 'mesh'in doc['nodes'][i]};native_mesh=mesh_nodes&animated;static_mesh=mesh_nodes-native_mesh;assert native_mesh and static_mesh
o.mkdir();outputs={}
for name,keep_mesh in [('static',static_mesh),('native',native_mesh)]:
 keep=set(keep_mesh)
 while True:
  more={i for i,n in enumerate(doc['nodes'])if any(c in keep for c in n.get('children',[]))};new=keep|more
  if new==keep:break
  keep=new
 d=copy.deepcopy(doc)
 for i,n in enumerate(d['nodes']):
  if i not in keep_mesh:n.pop('mesh',None)
  if 'children'in n:n['children']=[c for c in n['children']if c in keep]
 for s in d['scenes']:s['nodes']=[i for i in s['nodes']if i in keep]
 if name=='static':
  d.pop('animations')
  assert d['scenes'][0]['nodes']==[44,171]
  assert doc['nodes'][44]['rotation']==[-0.7071067811865476,0,0,0.7071067811865476]
  # Retain the root-space interior in the standalone group's Z-up part frame.
  wrapper=len(d['nodes']);d['nodes'].append({'name':'scenery-tree18-inferred-interior','children':[171],'rotation':[0.7071067811865476,0,0,0.7071067811865476],'extras':{'scenery':True,'asset_group':'croisement03-group-033'}})
  d['nodes'][43]['children'].append(wrapper);d['scenes'][0]['nodes']=[44]
  # Opposite unit quaternions cancel exactly; all original mesh-node transforms remain unchanged.
  assert all(d['nodes'][i]==doc['nodes'][i] for i in static_mesh)

 text=json.dumps(d,separators=(',',':')).encode();text+=b' '*((-len(text))%4);data=struct.pack('<III',0x46546c67,2,20+len(text)+len(tail))+struct.pack('<II',len(text),0x4e4f534a)+text+tail;target=o/f'{name}-model.glb';target.write_bytes(data);assert data[20+len(text):]==tail
 outputs[name]={'path':str(target.resolve()),'sha256':sha(target),'mesh_nodes':sorted(keep_mesh),'binary_sha256':hashlib.sha256(tail).hexdigest()}
 for i in keep_mesh:
  assert d['nodes'][i]==doc['nodes'][i]
source_asset=a.transfer/'3d-assets/croisement03/croisement03-group-033/asset.json';asset=json.loads(source_asset.read_text());assert [x['source_obstacle']for x in asset['parts']]==[33,34];asset['parts'] += [{'node':n,'name':n,'scenery':True,'default_hidden':False} for n in ['scenery-tree18-united-forks','foliage-tree18-approved-static-crown','scenery-tree18-inferred-interior']];asset['resources']=[];assert asset['model']=='model.glb';(o/'asset.json').write_text(json.dumps(asset,indent=2)+'\n');scene_path=a.transfer/'scenes/croisement03.rhlos-map.json';scene=json.loads(scene_path.read_text());rows=[]
for path in sorted(a.contracts.glob('*.physical.json')):
 c=json.loads(path.read_text());assert len(c['targets'])==1;t=c['targets'][0];assert t['source_kind']=='map-animation'and t['target_index']==4;assert t['actions'][0]['clip']==doc['animations'][0]['name'];t['source']['model_sha256']=outputs['native']['sha256'];target=o/path.name;target.write_text(json.dumps(c,indent=2)+'\n');rows.append({'mission':c['mission'],'path':str(target.resolve()),'sha256':sha(target),'prior_contract_sha256':sha(path)})
assert len(rows)==7
report={'status':'PRIVATE_PARTITION_REQUIRES_PLACED_BROWSER_PROOF','approved_model_sha256':sha(model),'approval_sha256':sha(a.approval),'frozen_manifest_sha256':sha(a.manifest),'outputs':outputs,'contracts':rows,'canonical_guards':{'map_sha256':sha(scene_path),'descriptor_sha256':sha(source_asset),'model_sha256':sha(source_asset.parent/'model.glb')},'descriptor':{'path':str((o/'asset.json').resolve()),'sha256':sha(o/'asset.json'),'gameplay_unchanged':asset['gameplay']==json.loads(source_asset.read_text())['gameplay'],'obstacle_parts_unchanged':asset['parts'][:2]==json.loads(source_asset.read_text())['parts'],'added_visual_parts':3},'checks':{'shared_mesh_nodes':len(static_mesh&native_mesh),'missing_mesh_nodes':len(mesh_nodes-(static_mesh|native_mesh)),'binary_preserved':True,'transforms_preserved':True},'remaining':['Complete source presentation contracts/resources and staged map source hashes.','Production placed browser proof, loading failure fallback and fourteen source phases.','Root sole canonical integration.']};(o/'partition.json').write_text(json.dumps(report,indent=2)+'\n');print({'static':len(static_mesh),'native':len(native_mesh),'contracts':len(rows)})
