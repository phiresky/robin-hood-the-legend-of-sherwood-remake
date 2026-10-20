from pathlib import Path
import json,hashlib
L=Path('work/active/york/tree42-worker-resume-v1');I=L/'selected-generation-metadata-oct20-v1';S=L/'eight-house-integration-scope-oct20-v1';root='/home/phire/data/dev/2026/robin-hood-the-legend-of-sherwood/';base='level-editor/work/active/york/restart2/restart204-eight-approved-house-textures-v1/east-source-acceptance-v1/approved-generation-v1';B=I/base;h=lambda p:hashlib.sha256(p.read_bytes()).hexdigest();records=[];expected='aa12b8eb9a24669a241b2466aae81de67996d1635ea44b702be7d21955909275'
chain=[L/'eight-house-editable-input-oct20-v1'/base/'adjacency-completed-v1/completion.json',B/'underside-seams-v1/completion.json',B/'underside-baked-v1/combine.json',B/'visible-seams-v1/completion.json',B/'plinth-completed-v2/completion.json',B/'baked-v3/combine.json']
for p in chain:
 j=json.loads(p.read_text());out=j.get('model_sha256',j.get('worker_out_sha256'));assert out==expected,(p,out,expected);source=j.get('source_sha256',j.get('source_model_sha256',j.get('worker_in_sha256')));records.append({'record':str(p),'record_sha256':h(p),'output_sha256':out,'input_sha256':source});expected=source
assert expected=='cf82aa8f908232b8cdd12e0b00eefc8d55d8dc0ae517c6a12733314f4ba091e0'
requests={}
def add(path,sha,role):
 path=str(path).removeprefix(root)
 if path in requests:assert requests[path]['sha256']==sha
 else:requests[path]={'path':path,'sha256':sha,'role':role}
for combine in ['baked-v3/combine.json','underside-baked-v1/combine.json']:
 c=json.loads((B/combine).read_text());a=c['assets'][0];folder=I/a['experiment'].removeprefix(root);prep=json.loads((folder/'preparation.json').read_text());review=json.loads((folder/'generated-review.json').read_text());assert review['generated_preserved_sha256']==a['generated_preserved_sha256'];gens=list(folder.glob('generation-*/generation.json'));assert len(gens)==1;g=json.loads(gens[0].read_text());add(g['outputDirectory']+'/generated-preserved.png',a['generated_preserved_sha256'],'exact selected composite');add(g['outputDirectory']+'/generated-raw.png',None,'selected generation raw; no retained raw SHA metadata, verify against exact API cache response')
 for name in ['input.png','mask.png','solid.png']:add(a['experiment']+'/'+name,prep['files'][name],'selected synthesis '+name)
 for r in g.get('auxiliary_references',{}).get('references',[]):
  add(r['file'],r['sha256'],'supplementary reference')
  if r.get('parent'):add(r['parent'],r['parent_sha256'],'reference crop parent')
(S/'east-selected-image-request.json').write_text(json.dumps({'status':'EXACT_SUPERSEDING_APPROVED_WORKER_CHAIN_BOUND','final_worker_sha256':records[0]['output_sha256'],'source_worker_sha256':expected,'reverse_chain':records,'files':list(requests.values()),'excluded':'Original packets/east generated-review is REJECTED and is not used.'},indent=2)+'\n');print('East six-stage chain bound;',len(requests),'exact image paths, two raw SHA absent in metadata')
