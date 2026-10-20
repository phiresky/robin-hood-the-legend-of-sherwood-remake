from pathlib import Path
import json,hashlib,os,mmap,re,sys
R=Path.cwd();L=R/'work/active/york/tree42-worker-resume-v1';O=L/'eight-house-installed-browser-oct20-v1';P=O/'private-library';I=L/'installed-current-drift-oct20-v2';read=lambda p:json.loads(p.read_text());sha=lambda p:hashlib.file_digest(p.open('rb'),'sha256').hexdigest();T=read(I/'transfer.json')['files'];oldconfig=read(O/'config.json');wanted=[x['id']for x in oldconfig['expected']['assets']];protected=set(oldconfig['interaction_asset_ids']);before_sources={x['id']:x for x in read(P/'scenes/york.rhlos-map.json')['assetSources']};changes=[]
def diff(a,b,p=''):
 if type(a)!=type(b):return[(p,a,b)]
 if isinstance(a,dict):return sum([diff(a.get(k),b.get(k),p+'/'+k)for k in a.keys()|b.keys()],[])
 if isinstance(a,list):return sum([diff(x,y,p+'/'+str(i))for i,(x,y)in enumerate(zip(a,b))],[])if len(a)==len(b)else[(p,a,b)]
 return []if a==b else[(p,a,b)]
for r in T:
 source=I/'level-editor/library'/r['path'];assert sha(source)==r['sha256']
 if r['path']=='3d-assets/index.json':continue
 dest=P/r['path']
 if r['path'].endswith('asset.json'):
  original=L/'installed-eight-house-input-oct20-v1/level-editor/library'/r['path'];changes.append({'path':r['path'],'before_sha256':sha(original),'after_sha256':sha(source),'diff':diff(read(original),read(source))})
 dest.unlink();os.link(source,dest)
after_sources={x['id']:x for x in read(P/'scenes/york.rhlos-map.json')['assetSources']};assert all(before_sources[x]==after_sources[x]for x in protected)
source=I/'level-editor/library/3d-assets/index.json';decoder=json.JSONDecoder();entries={}
with source.open('rb')as f,mmap.mmap(f.fileno(),0,access=mmap.ACCESS_READ)as mm:
 matches=list(re.finditer(rb'\{\s*"id"\s*:\s*"([^"\n]+)"\s*,\s*"name"\s*:',mm))
 for match in matches:
  aid=match.group(1).decode()
  if aid not in wanted:continue
  assert aid not in entries,'Duplicate selected index entry'
  length=1048576
  while True:
   try:entry,used=decoder.raw_decode(mm[match.start():match.start()+length].decode());break
   except json.JSONDecodeError:
    assert match.start()+length<len(mm),'Truncated selected index entry';length*=2
  assert entry['id']==aid and 'source_map'in entry and 'descriptor'in entry and 'model'in entry;entries[aid]=entry
assert len(entries)==len(wanted);selected=[entries[x]for x in wanted];(P/'3d-assets/index.json').write_text(json.dumps({'version':1,'assets':selected},indent=2)+'\n');(O/'index-scope.json').write_text(json.dumps({'source':str(source.relative_to(R)),'source_sha256':sha(source),'index_entry_header_matches':len(matches),'scope_entries':len(selected),'scoped_sha256':sha(P/'3d-assets/index.json'),'scope':'Exact same271York entries, decoded independently from current canonical index; global catalog excluded.'},indent=2)+'\n')
sys.path.insert(0,str(R/'level-editor/refinement'));from stored_map import expand_document
from scene_manifest import scene_metadata
from prepare_publication_browser import bound_patches
expanded=expand_document(P,read(P/'scenes/york.rhlos-map.json'));meta=scene_metadata(P,expanded);generated={}
for m in meta.get('materials',[]):
 h=m.get('extras',{}).get('generated_source_sha256')
 if h:generated[h]=generated.get(h,0)+1
config=oldconfig;config['expected'].update(groups=len(expanded['groups']),parts=len(expanded['objects']),assets=selected,generated_materials=generated,required_patches=sorted(bound_patches(meta['nodes'],expanded)));config['files']=[{'path':str(p.relative_to(P)),'url':'/@fs/'+str(p),'sha256':sha(p)}for p in sorted(P.rglob('*'))if p.is_file()];(O/'config.json').write_text(json.dumps(config,indent=2)+'\n');canonical=read(O/'canonical-source-pins.json');updates={r['path']:r['sha256']for r in T}
for r in canonical['files']:
 if r['path']in updates:r['sha256']=updates[r['path']]
(O/'canonical-source-pins.json').write_text(json.dumps(canonical,indent=2)+'\n');(O/'rebase-v2.json').write_text(json.dumps({'status':'CURRENT_BYTES_REBASED_EIGHT_PUBLISHED_BINDINGS_EXACT','changes':changes,'scene_sha256':sha(P/'scenes/york.rhlos-map.json'),'scope':'Unrelated context descriptor drift recorded, no eight-house binding change; static editor proof only. Root checks latest canonical pins before/after.'},indent=2)+'\n');print(json.dumps({'changes':changes,'scene':sha(P/'scenes/york.rhlos-map.json')}))
