"""Stream the current global catalog to request only York context derivatives."""
from pathlib import Path
import json,hashlib
L=Path('work/active/york/tree42-worker-resume-v1');I=L/'current-index-input-oct20-v1';O=L/'eight-house-browser-packet-oct20-v1';p=I/'level-editor/library/3d-assets/index.json';h=hashlib.file_digest(p.open('rb'),'sha256').hexdigest();doc=json.loads((L/'eight-house-integration-scope-oct20-v1/proposed-york.rhlos-map.json').read_text());refs={r['id']:r for r in doc['assetSources']+doc['sceneAssets']};changed={r['asset_id']for r in json.loads((L/'eight-house-integration-scope-oct20-v1/scope.json').read_text())['assets']};wanted=set(refs)-changed;selected=[];decoder=json.JSONDecoder()
with p.open()as stream:
 buf=stream.read(65536);start=buf.index('"assets"');start=buf.index('[',start);buf=buf[start+1:];eof=False
 while True:
  buf=buf.lstrip(' \r\n\t,')
  if buf.startswith(']'):break
  try:entry,end=decoder.raw_decode(buf)
  except json.JSONDecodeError:
   extra=stream.read(1048576)
   if not extra:raise
   buf+=extra;continue
  buf=buf[end:]
  if entry['id']in wanted:
   ref=refs[entry['id']];assert '3d-assets/'+entry['descriptor']==ref['descriptor'];assert entry['descriptor_sha256']==ref['descriptor_sha256'];assert '3d-assets/'+entry['model']==ref['model'];selected.append(entry)
assert {e['id']for e in selected}==wanted
requests=[]
for e in selected:
 for kind in ['lossy_model','preview_model']:
  if kind in e:
   for suffix in ['', '.receipt.json']:requests.append({'asset':e['id'],'path':'level-editor/library/3d-assets/'+e[kind]+suffix,'receipt_expected_source_model_sha256':refs[e['id']]['model_sha256'] if kind=='lossy_model' else None})
(O/'current-context-index.json').write_text(json.dumps({'version':1,'assets':selected},separators=(',',':'))+'\n');(O/'context-derivative-request.json').write_text(json.dumps({'source_index_sha256':h,'assets':len(selected),'files':requests,'missing_index_hashes':'Index names derivatives but does not contain their SHA values; transfer hashes and receipt source/output binding must be verified afterward.'},indent=2)+'\n');print('Selected',len(selected),'context assets; requested',len(requests),'derivative/receipt files')
