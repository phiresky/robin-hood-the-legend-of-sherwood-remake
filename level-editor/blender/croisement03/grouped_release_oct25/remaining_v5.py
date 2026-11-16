"""Continue remaining mission scopes with collision-safe saved-copy identity and exact mission checks."""
from pathlib import Path
import json,hashlib,shutil,subprocess
WT=Path(__file__).resolve().parents[4];B=WT/'level-editor/work/active/croisement03/recovery-oct12-v1';old=B/'bank-archer-mounds-browser-oct25-v4';new=B/'archer-mounds-browser-oct25-v5';sha=lambda p:hashlib.sha256(Path(p).read_bytes()).hexdigest();load=lambda p:json.loads(Path(p).read_text())
def dump(p,x):p.write_text(json.dumps(x,indent=2)+'\n')
completed=load(old/'browser-result/artifacts/completed-scopes.json');assert len(completed)==1 and completed[0]['phase']=='bank' and completed[0]['checks']==38
assert not (new/'browser-result').exists();shutil.copytree(old,new,ignore=shutil.ignore_patterns('browser-result','__pycache__'),dirs_exist_ok=True)
helper="""// Keep the exact normal-editor save label; later copies must not read an earlier phase's OPFS file.
window.savedCopyStorageName = name => name==='croisement03 (Modified)'?'croisement03':name;
"""
for phase,key in [('archer','mounds-reopen'),('mounds','mounds-0600-reopen')]:
 p=new/phase/'check.js';s=p.read_text();s=s.replace(" progress('save');"," progress('save');\n const missionBeforeSave=structuredClone(v.bindings.document().mission);\n check('Current mission exists before saving',!!missionBeforeSave?.importedFrom,missionBeforeSave?.importedFrom);")
 assert 'missionBeforeSave=' in s,phase
 oldline="const storedMap=JSON.parse(await(await(await dir.getFileHandle('croisement03.rhlos-map.json')).getFile()).text());"
 newline="""await until(()=>document.querySelector('[data-map-name]')?.getAttribute('data-map-name')!=='croisement03','new saved copy label');
 const savedMapName=document.querySelector('[data-map-name]').getAttribute('data-map-name');
 check('Saved copy has a concrete modified label',/^croisement03 \\(Modified(?: [2-9][0-9]*| 1[0-9]+)?\\)$/.test(savedMapName),savedMapName);
 const savedFileName=window.savedCopyStorageName(savedMapName)+'.rhlos-map.json';
 const storedMap=JSON.parse(await(await(await dir.getFileHandle(savedFileName)).getFile()).text());
 check('Saved document preserves the complete imported mission',JSON.stringify(storedMap.mission)===JSON.stringify(missionBeforeSave),{savedMapName,savedFileName,actualMission:storedMap.mission,expectedMission:missionBeforeSave});
 e.savedCopy={savedMapName,savedFileName,mission:storedMap.mission};"""
 assert oldline in s;s=s.replace(oldline,newline);s=s.replace('e.reloadExpectation={mission:last.mission,id:last.id};','e.reloadExpectation={mission:last.mission,id:last.id,savedMapName,savedFileName,missionDocument:missionBeforeSave};');p.write_text(s)
 p=new/phase/'editor.tsx';s=p.read_text();needle=f"const card = document.querySelector<HTMLButtonElement>(sessionStorage.getItem('{key}')?'.map-card-open[data-map=\"croisement03 (Modified)\"]':'.map-card-open[data-map=\"croisement03\"]');";assert needle in s
 s=s.replace(needle,f"const savedLabel=sessionStorage.getItem('{key}');\n  const card = document.querySelector<HTMLButtonElement>('.map-card-open[data-map=\"'+CSS.escape(savedLabel??'croisement03')+'\"]');");p.write_text(helper+s)
 p=new/phase/'reload-check.js';s=p.read_text();needle=" check('Editor mounted";assert needle in s;s=s.replace(needle,"\n check('Reload opened the exact saved copy',document.querySelector('[data-map-name]')?.getAttribute('data-map-name')===expected.savedMapName,{actual:document.querySelector('[data-map-name]')?.getAttribute('data-map-name'),expected:expected.savedMapName});\n check('Reload preserves the complete imported mission',JSON.stringify(v.bindings.document().mission)===JSON.stringify(expected.missionDocument),v.bindings.document().mission);\n"+needle);p.write_text(s)
p=new/'run.mjs';s=p.read_text();s=s.replace('${packet}/bank/index.html','${packet}/archer/index.html');s=s.replace("    {name:'bank',global:'c03BankConfig',reload:'c03BankReloadExpectation',key:'c03-bank-reopen',status:'LOAD_VIEWS_INSERT_SAVE_EXECUTED_PENDING_RELOAD'},\n",'');s=s.replace("if (phase.name!=='bank')","if (phase.name!=='archer')");s=s.replace("sessionStorage.setItem(${JSON.stringify(phase.key)},'true')","sessionStorage.setItem(${JSON.stringify(phase.key)},${JSON.stringify(result.evidence.reloadExpectation.savedMapName)})");s=s.replace('completed.length!==3','completed.length!==2').replace('PASS_C3_BANK052_ARCHER02_MOUNDS0600_GROUPED_SAVE_RELOAD','PASS_C3_ARCHER02_MOUNDS0600_REMAINING_SAVE_RELOAD');s=s.replace("canonical_library:manifest.library,","canonical_library:manifest.library,retained_bank_proof:manifest.retained_bank_proof,");p.write_text(s)
p=new/'run.mjs';s=p.read_text();s=s.replace('if (state.error) throw Error(state.error);',"if (state.error) { const partial=await ev('({archer:window.moundsEvidence,mounds:window.mounds0600Evidence})');await writeFile(join(output,name+'-partial-failure.json'),JSON.stringify(partial,null,2)+'\\n');throw Error(state.error); }");p.write_text(s)
proofs=[old/'browser-result/artifacts/bank-interaction-proof.json',old/'browser-result/artifacts/bank-reload-proof.json',old/'browser-result/artifacts/completed-scopes.json',old/'browser-result/artifacts/failure.json']
for c in completed[0]['captures']:proofs.append(old/'browser-result/artifacts'/(c+'.png'))
m=load(old/'manifest.json');m.update(runtime_sealed=False,status='PREPARED_UNSEALED_REMAINING_SCOPES_ONLY',supersedes={'packet':str(old),'manifest_sha256':sha(old/'manifest.json'),'reason':'Correct normal saved-copy identity after multiple built-in saves in one disposable profile'},retained_bank_proof={'packet':str(old),'checks':38,'captures':9,'scope':'bank functional pass retained; archer/mounds completion not implied','files':{str(p):sha(p) for p in proofs}})
for key in ['sealed_shared','source_membership']:m.pop(key,None)
dump(new/'save-identity-regression.json',{'cause':'A prior bank phase already saved the first Modified copy. Archer normally allocated Modified2; the old fixture read bank copy and would reload it. Mission schema remains document.mission.importedFrom.','correction':'Read actual editor saved label, derive production storage filename, compare full mission object, and reopen exact label in both remaining phases.','prior_actual_archer_saved_bytes':'Not retained by old failed harness; preservation remains to be proven by this run, not assumed.','bank_not_rerun':True})
# Meaningful naming regression: simulate two normal saves with existing first copy.
script="""import assert from 'node:assert/strict';const storage=name=>name==='croisement03 (Modified)'?'croisement03':name;const occupied=new Set(['croisement03.rhlos-map.json']);const allocate=()=>{let n=1,label='croisement03 (Modified)';while(occupied.has(storage(label)+'.rhlos-map.json'))label='croisement03 (Modified '+(++n)+')';occupied.add(storage(label)+'.rhlos-map.json');return label;};assert.equal(allocate(),'croisement03 (Modified 2)');assert.equal(allocate(),'croisement03 (Modified 3)');assert.equal(storage('croisement03 (Modified 2)'),'croisement03 (Modified 2)');"""
subprocess.run(['node','--input-type=module','-e',script],check=True)
for phase in ['archer','mounds']:
 for name in ['check.js','reload-check.js']:subprocess.run(['node','--check',str(new/phase/name)],check=True)
subprocess.run(['node','--check',str(new/'run.mjs')],check=True)
checks={}
for phase in ['archer','mounds']:
 checks[phase]={'saved_label_captured': 'savedMapName=document.querySelector' in (new/phase/'check.js').read_text(),'complete_mission_before_save': 'missionBeforeSave' in (new/phase/'check.js').read_text(),'complete_mission_after_reload': 'expected.missionDocument' in (new/phase/'reload-check.js').read_text(),'reload_exact_saved_label': 'CSS.escape(savedLabel' in (new/phase/'editor.tsx').read_text()}
 assert all(checks[phase].values())
assert "{name:'bank'" not in (new/'run.mjs').read_text()
assert 'completed.length!==2' in (new/'run.mjs').read_text()
dump(new/'static-check.json',{'remaining_scopes':2,'bank_rerun':False,'prior_bank_checks':38,'save_identity_regressions':checks,'naming_collision_test':'PASS Modified2 then Modified3','all_geometry_motion_hash_and_reload_assertions_retained':True})
m['pins']={str(p):sha(p) for p in new.rglob('*') if p.is_file() and p.name!='manifest.json' and '__pycache__' not in p.parts};m['pins'].update({str(p):sha(p) for p in proofs});m['pins'].update({str(p):sha(p) for p in Path(__file__).parent.glob('*.py')});dump(new/'manifest.json',m);print(json.dumps({'packet':str(new),'manifest_sha256':sha(new/'manifest.json'),'no_launch':True,'runtime_sealed':False}))
