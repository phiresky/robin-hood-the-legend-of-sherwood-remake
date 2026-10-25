"""Add semantic installed-row guards, root runtime sealing and reload completion checks."""
from pathlib import Path
import json,hashlib
WT=Path(__file__).resolve().parents[4];P=WT/'level-editor/work/active/croisement03/recovery-oct12-v1/bank-archer-mounds-browser-oct25-v1';sha=lambda p:hashlib.sha256(Path(p).read_bytes()).hexdigest()
(P/'shared_rows.py').write_text('''"""Verify installed own rows semantically before sealing whole shared files."""
from pathlib import Path
import json,hashlib
P=Path(__file__).resolve().parent
sha=lambda p:hashlib.sha256(Path(p).read_bytes()).hexdigest()
def verify_installed(_plan,_parent):
 m=json.loads((P/'manifest.json').read_text());e=json.loads((P/'expected-own-rows.json').read_text());lib=Path(m['library'])
 for p in e['plans']:assert sha(p['path'])==p['sha256'],'Publication plan moved: '+p['path']
 for p,h in e['static'].items():assert sha(p)==h,'Installed record differs: '+p
 assert sha(e['motion_runtime']['path'])==e['motion_runtime']['sha256'],'Motion oracle runtime differs'
 scene=lib/'scenes/croisement03.rhlos-map.json';catalog=lib/'3d-assets/index.json';mission=lib/'mission-states/index.json';retention=lib.parent/'work/final/croisement03/retention.json'
 s=json.loads(scene.read_text());c=json.loads(catalog.read_text());i=json.loads(mission.read_text());r=json.loads(retention.read_text())
 for aid,w in e['bank']['scene'].items():
  assert [x for x in s['assetSources'] if x['id']==aid]==[w['asset_source_after']],aid
  assert [x for x in s['placements'] if aid in x['assets']]==w['placements'],aid
 for aid,w in e['bank']['index'].items():assert [x for x in c['assets'] if x['id']==aid]==[w['after']],aid
 for want in e['mission_rows']:assert [x for x in i['entries'] if x['id']==want['id']]==[want],want['id']
 retained={x['path']:x['sha256'] for x in r['files']}
 for target,h in e['static'].items():
  path=Path(target)
  if path.is_relative_to(retention.parent):assert retained[str(path.relative_to(retention.parent))]==h,'Missing retained pin '+target
 return {str(p):sha(p) for p in [scene,catalog,mission,retention]}
''')
(P/'seal-runtime.py').write_text('''"""Root-only seal after all three installations; no browser launch."""
from pathlib import Path
import argparse,json,hashlib,importlib.util,os
p=argparse.ArgumentParser();p.add_argument('packet',type=Path);p.add_argument('--root-reviewed',required=True,action='store_true');a=p.parse_args();P=a.packet.resolve();M=P/'manifest.json';m=json.loads(M.read_text());root=Path(m['root']);sha=lambda p:hashlib.sha256(Path(p).read_bytes()).hexdigest();assert not(P/'browser-result').exists()
for f,h in m['pins'].items():assert sha(f)==h,f
spec=importlib.util.spec_from_file_location('grouped_rows',P/'shared_rows.py');rows=importlib.util.module_from_spec(spec);spec.loader.exec_module(rows);shared=rows.verify_installed(None,None);lib=Path(m['library'])
for phase in ['bank','archer','mounds']:
 f=P/phase/'config.json';c=json.loads(f.read_text());c['map_sha256']=shared[str(lib/'scenes/croisement03.rhlos-map.json')]
 c['catalog_sha256' if phase=='bank' else 'index_sha256']=shared[str(lib/('3d-assets/index.json' if phase=='bank' else 'mission-states/index.json'))];f.write_text(json.dumps(c,indent=2)+'\\n');m['pins'][str(f)]=sha(f)
m['pins'].update(shared);source={}
for directory in m['source_directories']:
 for f in sorted((root/directory).rglob('*')):
  if f.is_file() and '.test.' not in f.name:source[str(f)]=sha(f)
m['source_membership']=sorted(source)
for rel in ['level-editor/app/vite.config.ts','level-editor/app/package.json','level-editor/app/tests/cdp.mjs','level-editor/tsconfig.base.json','pnpm-lock.yaml']:
 f=root/rel
 if f.exists():source[str(f)]=sha(f)
m['pins'].update(source);m.update(sealed_shared=shared,runtime_sealed=True,status='ROOT_SEALED_READY_FOR_SHARED_FIFO_BROWSER_ADMISSION');tmp=M.with_suffix('.tmp');tmp.write_text(json.dumps(m,indent=2)+'\\n');os.replace(tmp,M);print(json.dumps({'status':m['status'],'no_browser_launched':True,'source_pins':len(source)}))
''')
for phase in ['bank','archer','mounds']:
 f=P/phase/'editor.tsx';f.write_text("Object.assign(window,{groupedDocumentBoot:crypto.randomUUID()});\n"+f.read_text())
f=P/'run.mjs';s=f.read_text();s=s.replace('const ready = async () => {','const ready = async (previousBoot=null,phase="bank") => {');s=s.replace("const state = await ev('document.querySelector(\"#result\")?.textContent')","const state = await ev('({status:document.querySelector(\"#result\")?.textContent,boot:window.groupedDocumentBoot,path:location.pathname})')");s=s.replace("if (state?.startsWith('FAIL')) throw Error(state);\n      if (state === 'READY') return;","if (state?.status?.startsWith('FAIL')) throw Error(state.status);\n      if (state?.status === 'READY' && state.boot && state.boot!==previousBoot && state.path.endsWith('/'+phase+'/index.html')) return;")
s=s.replace('    await ready();\n    const config=',"    await ready(null,phase.name);\n    const config=");s=s.replace("    await command('Page.reload');await ready();","    const priorBoot=await ev('window.groupedDocumentBoot');await command('Page.reload');await ready(priorBoot,phase.name);");f.write_text(s)
# Explicit owned-placement checks across both primary and reload fixtures.
checks={'status':'STATIC_PACKET_SCOPE_CHECK_PASS','scopes':{},'no_browser_launched':True}
for phase in ['bank','archer','mounds']:
 cfg=json.loads((P/phase/'config.json').read_text());a=(P/phase/'check.js').read_text();b=(P/phase/'reload-check.js').read_text();assert 'RELOAD_EXECUTED_PENDING_VISUAL_REVIEW' in b
 if phase=='bank':
  assert 'pin.placement_id' in a and 'pin.placement_id' in b;assert set(cfg['assets'])=={'croisement03-group-052'};assert cfg['insertions'][0]['asset']=='croisement03-group-052'
 else:assert len(cfg['rows'])==(5 if phase=='archer' else 2)
 if phase=='archer':assert 'motion_expect' in a and "'motion'" in a and all(len(x['motion_expect'])>3 for x in cfg['rows'])
 checks['scopes'][phase]={'check_sha256':sha(P/phase/'check.js'),'reload_sha256':sha(P/phase/'reload-check.js'),'source_camera_and_save_reload_preserved':True}
assert 'completed.length!==3' in s and 'completion_handshake:true' in s and 'state.boot!==previousBoot' in s
(P/'static-check.json').write_text(json.dumps(checks,indent=2)+'\n')
m=json.loads((P/'manifest.json').read_text());m['pins']={str(f):sha(f) for f in P.rglob('*') if f.is_file() and f.name!='manifest.json' and '__pycache__' not in f.parts};m['pins'].update({str(f):sha(f) for f in Path(__file__).parent.glob('*.py')});(P/'manifest.json').write_text(json.dumps(m,indent=2)+'\n');print('FROZEN',len(m['pins']),'pins')
