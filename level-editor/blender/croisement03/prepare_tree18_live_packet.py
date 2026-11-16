"""Prepare a root-launched installed-library check without reading canonical files."""
import hashlib
import json
from pathlib import Path
import shutil

ROOT=Path(__file__).resolve().parents[3]
B=ROOT/'level-editor/work/active/croisement03/recovery-oct12-v1'
PREVIOUS=B/'tree18-root-browser-packet-v2'
OUTPUT=B/'tree18-live-browser-packet-v1'
assert not OUTPUT.exists()
OUTPUT.mkdir()
plan=json.loads((B/'tree18-root-publication-v2/publication-plan.json').read_text())
canonical=Path(plan['canonical_root'])
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
fixture=ROOT/'level-editor/blender/croisement03/tree18_live_browser_fixture.ts'
text=(ROOT/'level-editor/blender/croisement03/tree18_placed_browser_fixture.ts').read_text()
text=text.replace('for a staged Tree18.', 'for the installed canonical Tree18.')
text=text.replace("const cfg=await json(new URLSearchParams(location.search).get('config')!),entries=cfg.entries;", "const cfg=await json(new URLSearchParams(location.search).get('config')!);")
text=text.replace("if(path==='3d-assets/index.json')return new TextEncoder().encode(JSON.stringify(cfg.scoped_catalog)).buffer;",'')
text=text.replace("name:'Tree18 private library'", "name:'Installed canonical library'")
text=text.replace(" const full=await checked(cfg.scene)", " const missionIndex=await checked(cfg.mission_index);const entries=cfg.entry_ids.map((id:string)=>{const matches=missionIndex.entries.filter((x:any)=>x.id===id);assert(matches.length===1,'unique installed mission entry '+id);return matches[0];});report.installed={mission_index:cfg.mission_index,scene:cfg.scene,entry_ids:cfg.entry_ids,no_staged_payload_intercepts:true};\n const full=await checked(cfg.scene)")
text=text.replace("report.status='PASS_SCOPED_PRODUCTION_LOADER_AND_98_NATIVE_PHASES'", "report.status='PASS_LIVE_CANONICAL_TREE18_AND_98_NATIVE_PHASES'")
fixture.write_text(text)
config=json.loads((PREVIOUS/'config.json').read_text())
config.pop('scoped_catalog')
config['entry_ids']=[e['id'] for e in config.pop('entries')]
index_row=next(r for r in plan['files'] if r['target']=='level-editor/library/mission-states/index.json')
config['mission_index']={'path':'mission-states/index.json','sha256':index_row['after']}
(OUTPUT/'config.json').write_text(json.dumps(config,indent=2)+'\n')
for name in ['run.mjs','protocol.py','admit.py']:
    shutil.copyfile(PREVIOUS/name,OUTPUT/name)
(OUTPUT/'index.html').write_text('<!doctype html><html><body><div id="result">RUNNING</div><div id="view" style="width:1000px;height:700px"></div><script type="module" src="/@fs/'+str(fixture)+'"></script></body></html>')
manifest=json.loads((PREVIOUS/'manifest.json').read_text())
# Preserve production source and qualified material proof pins, discard private payloads.
old_library=Path(manifest['library'])
manifest['pins']={p:h for p,h in manifest['pins'].items() if not Path(p).is_relative_to(old_library) and not Path(p).is_relative_to(PREVIOUS) and not p.endswith('tree18_placed_browser_fixture.ts')}
for row in plan['files']:
    if row['target'].startswith('level-editor/library/'):
        manifest['pins'][str(canonical/row['target'])]=row['after']
for path in [fixture,*[OUTPUT/n for n in ['config.json','run.mjs','protocol.py','admit.py','index.html']]]:
    manifest['pins'][str(path)]=sha(path)
manifest.update(status='PREPARED_LIVE_CANONICAL_NO_WORKER_BROWSER',library=str(canonical/'level-editor/library'),port=5830,scope='Installed canonical catalog and mission index; exact group033 placement and seven missions x14 phases. No staged payload intercepts. No whole-map claim.')
(OUTPUT/'manifest.json').write_text(json.dumps(manifest,indent=2)+'\n')
print(json.dumps({'packet':str(OUTPUT),'manifest_sha256':sha(OUTPUT/'manifest.json'),'canonical_pins':sum(str(canonical/'level-editor/library') in p for p in manifest['pins'])}))
