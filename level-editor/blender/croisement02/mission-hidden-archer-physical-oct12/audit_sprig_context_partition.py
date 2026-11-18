"""Verify saved role partition preserves geometry and every outside material byte."""
from pathlib import Path
from collections import Counter
import json,sys,numpy as np
from build_retained_receiver_leaf_proof import load,arr,sha
ROOT=Path(__file__).resolve().parents[4];BASE=ROOT/'level-editor/work/active/croisement02'/sys.argv[1];OUT=BASE/'parent-context-v5'
source=BASE/'parent-context-v4/retained-tree04-context.glb';old,ob=load(source);binary=(OUT/'shared.bin').read_bytes();report=json.loads((OUT/'report.json').read_text());assert sha(source)==report['source_sha256'];assert sha(OUT/'shared.bin')==report['shared_buffer_sha256']
def image_bytes(d,b,im):
 v=d['bufferViews'][im['bufferView']];offset=v.get('byteOffset',0);return b[offset:offset+v['byteLength']]
def compare_primitive(p,q,d):
 assert p['material']==q['material']
 for name,ai in p['attributes'].items():assert np.array_equal(arr(old,ob,ai),arr(d,binary,q['attributes'][name]))
 assert len(p.get('targets',[]))==len(q.get('targets',[]))
 for a,b in zip(p.get('targets',[]),q.get('targets',[])):
  for name,ai in a.items():assert np.array_equal(arr(old,ob,ai),arr(d,binary,b[name]))
rows=[]
for frame in report['frames']:
 path=Path(frame['path']);assert sha(path)==frame['sha256'];d=json.loads(path.read_text());assert len(d['meshes'])==4
 for ni in range(3):assert d['nodes'][ni]==old['nodes'][ni]
 for mi,mesh in enumerate(old['meshes']):
  for pi,p in enumerate(mesh['primitives']):
   q=d['meshes'][mi]['primitives'][pi];compare_primitive(p,q,d);expected=arr(old,ob,p['indices']).reshape(-1,3);actual=arr(d,binary,q['indices']).reshape(-1,3)
   if mi==0 and pi==0:
    new=d['meshes'][3]['primitives'][0];actual=np.concatenate([actual,arr(d,binary,new['indices']).reshape(-1,3)])
    for name,ai in p['attributes'].items():
     if name!='TEXCOORD_0':assert np.array_equal(arr(old,ob,ai),arr(d,binary,new['attributes'][name]))
    for a,b in zip(p.get('targets',[]),new.get('targets',[])):
     for name,ai in a.items():assert np.array_equal(arr(old,ob,ai),arr(d,binary,b[name]))
   assert Counter(map(tuple,expected))==Counter(map(tuple,actual))
 assert d['materials'][:len(old['materials'])]==old['materials']
 for i,im in enumerate(old['images']):assert image_bytes(old,ob,im)==image_bytes(d,binary,d['images'][i])
 bg=ROOT/'level-editor/library/mission-states/croisement02/resources'/f"{report['background_sha256']}.png";assert image_bytes(d,binary,d['images'][-1])==bg.read_bytes()
 rows.append(dict(frame=frame['frame'],geometry_union_exact=True,original_attributes_morphs_exact=True,outside_materials_images_exact=True,background_bytes_exact=True))
(OUT/'saved-partition-audit.json').write_text(json.dumps(dict(status='PASS_EXACT_SAVED_PARTITION',source_sha256=sha(source),rows=rows,limits=['Checks partition preservation, not physical topology, depth, color sampling or approval.']),indent=2)+'\n');print('ALL14_EXACT_PARTITION_PASS')
