from pathlib import Path
import json,hashlib
L=Path('work/active/york/tree42-worker-resume-v1');I=L/'selected-generation-metadata-oct20-v1';S=L/'eight-house-integration-scope-oct20-v1';root='/home/phire/data/dev/2026/robin-hood-the-legend-of-sherwood/';h=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
for row in json.loads((I/'transfer.json').read_text()):assert h(I/row['path'])==row['sha256'],row['path']
requests={};bindings=[]
def add(p,sha,role):
 p=str(p).removeprefix(root)
 if p in requests:assert requests[p]['sha256']==sha
 else:requests[p]={'path':p,'sha256':sha,'role':role}
for a in json.loads((S/'synthesis-retention-bindings.json').read_text())['assets']:
 folder=I/a['experiment'].removeprefix(root);prep=json.loads((folder/'preparation.json').read_text());review=json.loads((folder/'generated-review.json').read_text());assert review['generated_raw_sha256']==a['generated_raw_sha256'] and review['generated_preserved_sha256']==a['selected_composite_sha256'];assert h(folder/'views.json')==a['views_sha256'];gens=list(folder.glob('generation-*/generation.json'));assert len(gens)==1,(a['asset'],gens);g=json.loads(gens[0].read_text());output=g['outputDirectory'];assert output.removeprefix(root)==str(gens[0].parent.relative_to(I));add(output+'/generated-raw.png',a['generated_raw_sha256'],'selected raw generation');add(output+'/generated-preserved.png',a['selected_composite_sha256'],'selected protected composite')
 for name in ['input.png','mask.png','solid.png']:add(a['experiment']+'/'+name,prep['files'][name],'approved synthesis '+name)
 aux=json.loads((folder/'auxiliary-references.json').read_text());assert aux['input_sha256']==prep['files']['input.png']and aux['lighting_sha256']==prep['files']['solid.png']
 for r in aux['references']:add(r['file'],r['sha256'],'supplementary material reference');add(r['parent'],r['parent_sha256'],'reference source crop provenance')
 bindings.append({'asset':a['asset'],'generation_json_sha256':h(gens[0]),'views_sha256':a['views_sha256'],'input_sha256':prep['files']['input.png'],'mask_sha256':prep['files']['mask.png'],'known_pixels_changed_reported':g['changedProtected'],'selection':'exact approved combine + generated-review hashes; unique generation record, not newest retry'})
(S/'seven-selected-image-request.json').write_text(json.dumps({'status':'METADATA_VERIFIED_BINARY_HASHES_TO_VERIFY','files':list(requests.values()),'bindings':bindings},indent=2)+'\n');print(len(requests),'exact image requests')
