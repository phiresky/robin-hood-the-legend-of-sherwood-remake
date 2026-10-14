"""Compare full hydrated terrain identity before state captures; preserve failed V4."""
from pathlib import Path
import json,hashlib,shutil,subprocess
L=Path(__file__).resolve().parent.parent;S=L/'browser-packet-v4';D=L/'browser-packet-v5'
def h(p):return hashlib.sha256(p.read_bytes()).hexdigest()
report=json.loads((L/'root-input/terrain-v5/hydration.json').read_text());assert report['status']=='PASS_ACTUAL_PRODUCTION_TERRAIN_HYDRATION';D.mkdir(exist_ok=False)
for name in json.loads((S/'packet-pins.json').read_text()):
 p=D/name;p.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(S/name,p)
for name in ['asset.json','hydration.json']:shutil.copyfile(L/'root-input/terrain-v5'/name,D/'root-input'/('terrain-'+name))
cfg=json.loads((D/'config.json').read_text());assert cfg['terrain']==report['stored_binding'];cfg['terrain_hydrated']=report['hydrated_binding'];(D/'config.json').write_text(json.dumps(cfg,separators=(',',':'))+'\n')
p=D/'check.js';s=p.read_text();needle=" const wait=async(fn,label)=>";assert needle in s;s=s.replace(needle," const canonical=x=>Array.isArray(x)?x.map(canonical):x&&typeof x==='object'?Object.fromEntries(Object.keys(x).sort().map(k=>[k,canonical(x[k])])):x;\n"+needle)
old="    const terrainBinding=doc.sceneAssets.find(s=>s.id===cfg.terrain.id);check('Exact terrain scene binding',JSON.stringify(terrainBinding)===JSON.stringify(cfg.terrain));const ground=v.groundNode;check('Actual terrain attached and visible',!!ground&&visible(ground));let terrainMeshes=0;ground.traverse(n=>{if(n.isMesh&&visible(n)){terrainMeshes++;check('Terrain geometry populated',n.geometry.attributes.position.count>0)}});check('Loaded terrain meshes',terrainMeshes>0);"
assert old in s;s=s.replace(old,'')
needle="  for(const batch of row.batches){";assert needle in s
new="""  const terrainBinding=doc.sceneAssets.find(s=>s.id===cfg.terrain.id);check('Exact hydrated terrain scene binding',JSON.stringify(canonical(terrainBinding))===JSON.stringify(canonical(cfg.terrain_hydrated)),{actual:terrainBinding,expected:cfg.terrain_hydrated});await wait(()=>v.groundNode&&visible(v.groundNode),'actual terrain attached and visible');const ground=v.groundNode;let terrainMeshes=0;ground.traverse(n=>{if(n.isMesh&&visible(n)){terrainMeshes++;check('Terrain geometry populated',n.geometry.attributes.position.count>0)}});check('Loaded terrain meshes',terrainMeshes>0);samples.push({mission:row.mission,stage:'terrain-identity-before-captures',binding:terrainBinding,mesh_count:terrainMeshes});
"""
s=s.replace(needle,new+needle);p.write_text(s)
p=D/'packet-scope.json';scope=json.loads(p.read_text());scope['terrain_identity']='Complete descriptor-hydrated scene reference via exact production parser; includes model_scene and resources. Checked before state captures. Exact model consumption and all five ray contacts unchanged.';p.write_text(json.dumps(scope,indent=2)+'\n')
(D/'packet-pins.json').write_text(json.dumps({str(p.relative_to(D)):h(p)for p in D.rglob('*')if p.is_file()},indent=2)+'\n')
for n in ['check.js','run.mjs']:subprocess.run(['node','--check',str(D/n)],check=True)
print(D)
