"""Target only the missing transition0 views; preserve completed functional/reload proofs."""
from pathlib import Path
import json,hashlib,shutil,subprocess
WT=Path(__file__).resolve().parents[4];B=WT/'level-editor/work/active/croisement03/recovery-oct12-v1';old=B/'archer-mounds-browser-oct25-v5';P=B/'archer-transition0-browser-oct25-v1';sha=lambda p:hashlib.sha256(Path(p).read_bytes()).hexdigest();load=lambda p:json.loads(Path(p).read_text())
def dump(p,x):p.write_text(json.dumps(x,indent=2)+'\n')
proof=old/'browser-result/artifacts/proof.json';assert load(proof)['failed']==0 and load(proof)['checks']==200
assert not P.exists();shutil.copytree(old,P,ignore=shutil.ignore_patterns('browser-result','__pycache__'))
s=(old/'archer/check.js').read_text();prefix=s[:s.index(" check('Actual editor fixture")];prefix=prefix.replace('http:[],motion:[]','http:[],motion:[],sourceFrames:[],cameraCaptures:[]');prefix=prefix.replace("await capture(base+'-'+tag);", "e.cameraCaptures.push({name:base+'-'+tag,azimuth:az,elevation:35,center:center.toArray(),span,frustum:Math.max(span*1.6,60),targetBox:{min:c.box.min.toArray(),max:c.box.max.toArray()},canvas:window.assertBoundedCanvas()});await capture(base+'-'+tag);")
body=r'''
 check('Actual editor fixture available',v&&T&&cfg);
 check('Editor mounted for targeted capture',!!document.querySelector('div#root.app.editor-app')&&document.querySelector('#root').contains(v.renderer.domElement));
 await until(()=>{try{window.assertBoundedCanvas();return true;}catch{return false;}},'bounded canvas');e.canvas=window.assertBoundedCanvas();
 await fetched('scenes/croisement03.rhlos-map.json',cfg.map_sha256);
 const modeButton=()=>[...document.querySelectorAll('nav[aria-label="Editor mode"] button')].find(b=>b.textContent.trim()==='Mission');
 for(const mission of [...new Set(cfg.rows.map(r=>r.mission))]){
  await until(()=>modeButton()&&!modeButton().disabled,'Mission mode');modeButton().click();
  await until(()=>sel('Mission'),'mission picker');const opt=[...sel('Mission').options].find(o=>o.value.toLowerCase()===mission.toLowerCase()||o.textContent.toLowerCase().includes(mission.toLowerCase()));check('Target mission option '+mission,!!opt);
  const picker=sel('Mission');picker.value=opt.value;picker.dispatchEvent(new Event('change',{bubbles:true}));
  await until(()=>String(v.bindings.document()?.mission?.importedFrom??'').toLowerCase()===mission.toLowerCase(),'imported target mission');
  await until(()=>modeButton()?.getAttribute('aria-pressed')==='true'||(modeButton()?.click(),false),'Mission mode after import');
  const label=[...document.querySelectorAll('label')].find(x=>x.textContent.trim()==='Show characters');const toggle=label?.querySelector('input[type="checkbox"]');check('Character overlay control available',!!toggle);if(toggle.checked)toggle.click();await until(()=>!toggle.checked,'characters hidden');
  await fetched('mission-states/index.json',cfg.index_sha256);
  for(const m of cfg.rows.filter(r=>r.mission===mission)){
   await choose('State preview asset',m.id);await fetched(m.contract.path,m.contract.sha256);
   await choose('State preview view','motion');await fetched(m.motion_frames[0].model,m.motion_frames[0].model_sha256);await seek(0);
   check('Production oracle tick0 selects transition0 '+m.id,m.motion_expect.find(x=>x.tick===0)?.state==='transition-0');
   const c=await expectCover(m,'transition-0',m.motion_frames[0],'Targeted transition0 cover at exact site');
   const source=m.frames[1];await fetch('/library/'+source.path);await fetched(source.path,source.sha256);e.sourceFrames.push({id:m.id,source});
   await closeups('archer-'+m.slug+'-transition-0',c);e.motion.push({id:m.id,tick:0,state:'transition-0'});
  }
 }
 check('All five transition0 contracts captured',e.motion.length===5,e.motion);
 check('Twenty framed target views captured',e.captures.length===20,e.captures);
 return {status:'TARGETED_TRANSITION0_CAPTURE_COMPLETE',checks:e.checks,evidence:e};
})()
'''
(P/'archer/check.js').write_text(prefix+body)
s=(old/'run.mjs').read_text();s=s.replace("    {name:'mounds',global:'mounds0600Config',reload:'mounds0600ReloadExpectation',key:'mounds-0600-reopen',status:'MISSION_STATES_PLAYED_AND_SAVED_RELOAD_PENDING'}",'')
s=s.replace("status:'MISSION_STATES_PLAYED_AND_SAVED_RELOAD_PENDING'","status:'TARGETED_TRANSITION0_CAPTURE_COMPLETE'")
a=s.index('    await ev(`sessionStorage.setItem');b=s.index("    await writeFile(join(output,'completed-scopes.json')",a)
s=s[:a]+"    const own=result.checks;if(own.some(c=>!c.pass))throw Error('Target capture failed assertions');checks.push(...own);completed.push({phase:'archer-transition0',interaction:result.status,checks:own.length,captures:result.evidence.captures});\n"+s[b:]
s=s.replace('completed.length!==2','completed.length!==1').replace('PASS_C3_ARCHER02_MOUNDS0600_REMAINING_SAVE_RELOAD','PASS_C3_ARCHER02_TRANSITION0_TARGETED_CAPTURE');s=s.replace('retained_bank_proof:manifest.retained_bank_proof','retained_completed_v5:manifest.retained_completed_v5');(P/'run.mjs').write_text(s)
m=load(old/'manifest.json');m.update(runtime_sealed=False,status='PREPARED_UNSEALED_TRANSITION0_TARGETS_ONLY',supersedes={'packet':str(old),'manifest_sha256':sha(old/'manifest.json'),'reason':'Supplement only missing transition0 placed-model views; no repeated save/reload or other states'},retained_completed_v5={'path':str(proof),'sha256':sha(proof),'functional_checks':200,'not_rerun':True})
for key in ['sealed_shared','source_membership']:m.pop(key,None)
dump(P/'static-check.json',{'scope':'5contracts transition0 at tick0,4camera views each','captures_expected':20,'other_states_not_replayed':True,'save_reload_not_repeated':True,'character_overlays_hidden_through_UI':True,'preserved_hash_oracle_position_and_bounded_canvas_checks':True,'source_frames_fetched_and_pinned':True,'new_camera_capture_metadata':True})
for file in [P/'archer/check.js',P/'run.mjs']:subprocess.run(['node','--check',str(file)],check=True)
assert "Page.reload" not in (P/'run.mjs').read_text();assert "save().click" not in (P/'archer/check.js').read_text();assert "closeups('archer-'+m.slug+'-transition-0'" in (P/'archer/check.js').read_text()
m['pins']={str(p):sha(p) for p in P.rglob('*') if p.is_file() and p.name!='manifest.json' and '__pycache__' not in p.parts};m['pins'][str(proof)]=sha(proof);m['pins'].update({str(p):sha(p) for p in Path(__file__).parent.glob('*.py')});dump(P/'manifest.json',m);print(json.dumps({'packet':str(P),'manifest_sha256':sha(P/'manifest.json'),'unsealed':True,'no_browser_launched':True}))
