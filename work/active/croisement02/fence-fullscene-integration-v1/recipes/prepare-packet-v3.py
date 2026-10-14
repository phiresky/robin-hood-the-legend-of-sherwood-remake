"""Preserve V2; check actual full catalog HTTP response before any browser admission."""
from pathlib import Path
import hashlib,json,shutil,subprocess
L=Path(__file__).resolve().parent.parent;S=L/'browser-packet-v2';D=L/'browser-packet-v3'
def h(p):
 with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
D.mkdir(exist_ok=False)
for name in json.loads((S/'packet-pins.json').read_text()):
 p=D/name;p.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(S/name,p)
comparison=json.loads((L/'root-input/catalog-current-v3/comparison.json').read_text())
assert comparison['status']=='PASS_SCOPE_UNCHANGED' and comparison['headers_unchanged'] and not comparison['protected_changed_ids']
assert h(L/'root-input/catalog-current-v3/index.json')==comparison['current_sha256']
depfile=D/'root-input/dependencies.json';deps=json.loads(depfile.read_text());assert deps['3d-assets/index.json']['sha256']==comparison['old_sha256']
deps['3d-assets/index.json']['sha256']=comparison['current_sha256'];depfile.write_text(json.dumps(deps,indent=2)+'\n')
shutil.copyfile(L/'root-input/catalog-current-v3/comparison.json',D/'root-input/catalog-comparison.json')
shutil.copyfile(L/'recipes/catalog-http.mjs',D/'catalog-http.mjs')
p=D/'run.mjs';s=p.read_text();s="import{checkCatalogHTTP}from'./catalog-http.mjs';\n"+s
needle="let sceneReceipt;try{sceneReceipt=await checkSceneHTTP(origin,discovery);"
replacement="""let sceneReceipt;try{let catalogReceipt;try{catalogReceipt=await checkCatalogHTTP(origin,deps['3d-assets/index.json'])}catch(e){await writeFile(join(packet,process.argv.includes('--http-preflight')?'catalog-http-preflight-failure.json':'browser-v1/catalog-http-failure.json'),JSON.stringify(e.receipt??{error:String(e)},null,2));throw e}await writeFile(join(packet,process.argv.includes('--http-preflight')?'catalog-http-preflight.json':'browser-v1/catalog-http.json'),JSON.stringify(catalogReceipt,null,2));sceneReceipt=await checkSceneHTTP(origin,discovery);"""
assert needle in s;s=s.replace(needle,replacement);p.write_text(s)
p=D/'admit.py';s=p.read_text();needle=" return len(manifest)";assert needle in s;s=s.replace(needle," subprocess.run(['node','--expose-gc',str(O/'run.mjs'),'--http-preflight'],cwd=R,check=True)\n"+needle);p.write_text(s)
scope=json.loads((D/'packet-scope.json').read_text());scope['catalog_http_gate']='Actual full catalog GET and streamed SHA256, before queue and after admission, with status and bounded error body retained; all prior resource pins and geometry checks preserved.';(D/'packet-scope.json').write_text(json.dumps(scope,indent=2)+'\n')
(D/'packet-pins.json').write_text(json.dumps({str(p.relative_to(D)):h(p) for p in D.rglob('*') if p.is_file()},indent=2)+'\n')
for name in ['check.js','run.mjs','catalog-http.mjs']:subprocess.run(['node','--check',str(D/name)],check=True)
print(D)
