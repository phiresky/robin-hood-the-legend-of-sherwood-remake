from pathlib import Path
import json,hashlib,os,re,sys
R=Path.cwd();L=R/'work/active/york/tree42-worker-resume-v1';B=L/'eight-house-browser-packet-oct20-v1';I=L/'installed-eight-house-input-oct20-v1';O=L/'eight-house-installed-browser-oct20-v1';P=O/'private-library';P.mkdir(parents=True,exist_ok=True);sha=lambda p:hashlib.file_digest(p.open('rb'),'sha256').hexdigest();read=lambda p:json.loads(p.read_text())
comparison=read(I/'canonical-route-comparison.json');rows=comparison['files'];assert len(rows)==1565
for r in rows:
 if r['path']=='3d-assets/index.json':continue
 old=B/'private-library'/r['path'];new=I/'level-editor/library'/r['path'];source=new if new.exists()else old;assert sha(source)==r['sha256'],r['path'];dest=P/r['path'];dest.parent.mkdir(parents=True,exist_ok=True)
 if not dest.exists():os.link(source,dest)
 assert sha(dest)==r['sha256']
# Only the current York palette is exposed, exactly as in candidate proof. Stream global index to avoid a large allocation.
wanted={a['id']for a in read(B/'config.json')['expected']['assets']};source=I/'level-editor/library/3d-assets/index.json';expected=next(r['sha256']for r in rows if r['path']=='3d-assets/index.json');assert sha(source)==expected;decoder=json.JSONDecoder();selected=[];count=0
with source.open()as stream:
 buffer=stream.read(1048576);match=re.search(r'"assets"\s*:\s*\[',buffer);assert match;buffer=buffer[match.end():]
 while True:
  buffer=buffer.lstrip()
  if buffer.startswith(','):buffer=buffer[1:].lstrip()
  if buffer.startswith(']'):break
  while True:
   try:entry,end=decoder.raw_decode(buffer);break
   except json.JSONDecodeError:
    more=stream.read(1048576);assert more,'Truncated index';buffer+=more
  buffer=buffer[end:];count+=1
  if entry['id']in wanted:selected.append(entry)
assert len(selected)==len(wanted)==271
old_order=[a['id']for a in read(B/'config.json')['expected']['assets']];selected.sort(key=lambda a:old_order.index(a['id']));(P/'3d-assets/index.json').write_text(json.dumps({'version':1,'assets':selected},indent=2)+'\n')
(O/'index-scope.json').write_text(json.dumps({'source_sha256':expected,'source':str(source.relative_to(R)),'global_entries':count,'scope_entries':len(selected),'scope':'Exact current canonical index entries for the same271York palette IDs; other maps excluded. This is an explicit byte-derived index subset, not a full global palette proof.','scoped_sha256':sha(P/'3d-assets/index.json')},indent=2)+'\n')
for name in ['publication-check.js','verify_publication.mjs','serve-browser.sh','prepare-authority.mjs']:(O/name).write_text((B/name).read_text().replace('devserver-v2.log','devserver.log'))
s=(B/'admit-browser.py').read_text().replace('eight-house-browser-packet-oct20-v1','eight-house-installed-browser-oct20-v1').replace('root-browser-run-v2','root-browser-run-v1').replace('default=5194','default=5195');(O/'admit-browser.py').write_text(s)
# Recompute all full-map and patch expectations from installed source descriptors.
sys.path.insert(0,str(R/'level-editor/refinement'));from scene_manifest import scene_metadata
from prepare_publication_browser import bound_patches
from stored_map import expand_document
stored=read(P/'scenes/york.rhlos-map.json');expanded=expand_document(P,stored);meta=scene_metadata(P,expanded);generated={}
for material in meta.get('materials',[]):
 identity=material.get('extras',{}).get('generated_source_sha256')
 if identity:generated[identity]=generated.get(identity,0)+1
config=read(B/'config.json');runtime={}
for path,h in read(B/'runtime-source-pins.json').items():
 sourcepath=Path(path)
 if sourcepath.parent==B:sourcepath=O/sourcepath.name
 runtime[str(sourcepath)]=sha(sourcepath)
config.update(mode='installed-canonical-byte-mirror-scoped-york',stage=str(O),files=[{'path':str(p.relative_to(P)),'url':'/@fs/'+str(p),'sha256':sha(p)}for p in sorted(P.rglob('*'))if p.is_file()],protected_live_files=runtime,browser_profile_root='/tmp/york8-installed-oct20',scope='Installed eight-house editor verification against staged current canonical bytes, same271York palette scope, full current scene/patch context. No full mission runtime or global palette claim.')
config['expected'].update(groups=len(expanded['groups']),parts=len(expanded['objects']),ungrouped_parts=sum(not x.get('group')for x in expanded['objects']),width=expanded['size'][0],assets=selected,generated_materials=generated,required_patches=sorted(bound_patches(meta['nodes'],expanded)))
(O/'config.json').write_text(json.dumps(config,indent=2)+'\n');(O/'runtime-source-pins.json').write_text(json.dumps(runtime,indent=2)+'\n');(O/'canonical-source-pins.json').write_text(json.dumps(comparison,indent=2)+'\n');print(json.dumps({'routes':len(config['files']),'palette':len(selected),'scene_sha256':sha(P/'scenes/york.rhlos-map.json'),'status':'PREPARED_NOT_LAUNCHED'}))
