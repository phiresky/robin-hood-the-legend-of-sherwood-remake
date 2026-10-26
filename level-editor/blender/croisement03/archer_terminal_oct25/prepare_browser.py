"""Stage targeted authored poses and terminal absence; root seals after installation."""
from pathlib import Path
import json,hashlib,shutil,subprocess
WT=Path(__file__).resolve().parents[4];B=WT/'level-editor/work/active/croisement03/recovery-oct12-v1';O=B/'archer-terminal-correction-oct25-v1';old=B/'archer-transition0-browser-oct25-v1';P=B/'archer-terminal-browser-oct25-v1'
sha=lambda p:hashlib.sha256(Path(p).read_bytes()).hexdigest();load=lambda p:json.loads(Path(p).read_text())
def dump(p,x):p.write_text(json.dumps(x,indent=2)+'\n')
assert not P.exists();shutil.copytree(old,P,ignore=shutil.ignore_patterns('__pycache__','browser-result'))
s=(P/'archer/check.js').read_text();a=s.index(' // Normal-editor');b=s.index(' const v=',a);s=s[:a]+' // Check all authored poses and explicit disappearance after transition completion.\n'+s[b:]
a=s.index("   await choose('State preview view','motion');");b=s.index('\n  }\n }',a)
s=s[:a]+r'''
   await choose('State preview view','initial');await fetched(m.initial.model,m.initial.model_sha256);
   const initial=await expectCover(m,'initial',m.initial,'Initial authored cover');
   const framing={box:initial.box.clone()};
   await closeups('archer-'+m.slug+'-initial',framing);
   for(const source of m.frames){await fetch('/library/'+source.path);await fetched(source.path,source.sha256);e.sourceFrames.push({id:m.id,source});}
   await choose('State preview view','motion');
   for(const tick of [0,1,2,3,4]){
    await seek(tick);const expected=m.motion_expect.find(x=>x.tick===tick);const frame=Math.floor(tick/2);
    check('Clock oracle '+m.id+' tick'+tick,expected?.state==='transition-'+frame,expected);
    await fetched(m.motion_frames[frame].model,m.motion_frames[frame].model_sha256);
    await expectCover(m,'transition-'+frame,m.motion_frames[frame],'Authored motion pose tick'+tick);
    if(tick%2===0)await closeups('archer-'+m.slug+'-transition-'+frame,framing);
    e.motion.push({id:m.id,tick,state:expected.state});
   }
   await seek(5);await until(()=>covers().length===0,'terminal motion has no cover');
   check('Terminal motion removes FX '+m.id,covers().length===0,coverSummary());
   check('Oracle remains absent beyond terminal '+m.id,[5,6].every(t=>m.motion_expect.find(x=>x.tick===t)?.state==='absent'));
   await closeups('archer-'+m.slug+'-terminal-tick5-absent',framing);
   await choose('State preview view','applied');await until(()=>covers().length===0&&hint(),'applied cover absent');
   check('Applied endpoint absent '+m.id,covers().length===0&&hint(),coverSummary());
   await closeups('archer-'+m.slug+'-applied-absent',framing);
   e.motion.push({id:m.id,tick:5,state:'absent',applied:'absent'});
'''+s[b:]
s=s.replace("check('All five transition0 contracts captured',e.motion.length===5,e.motion);","check('All five contracts and terminal states checked',e.motion.length===30,e.motion);")
s=s.replace("check('Twenty framed target views captured',e.captures.length===20,e.captures);","check('All 120 same-camera pose and absence views captured',e.captures.length===120,e.captures);")
s=s.replace('TARGETED_TRANSITION0_CAPTURE_COMPLETE','TARGETED_TERMINAL_PARITY_COMPLETE');(P/'archer/check.js').write_text(s)
r=(P/'run.mjs').read_text().replace('TARGETED_TRANSITION0_CAPTURE_COMPLETE','TARGETED_TERMINAL_PARITY_COMPLETE').replace('PASS_C3_ARCHER02_TRANSITION0_TARGETED_CAPTURE','PASS_C3_ARCHER02_AUTHORED_POSES_AND_TERMINAL_ABSENCE').replace("phase:'archer-transition0'","phase:'archer-terminal-parity'");(P/'run.mjs').write_text(r)
changes=load(O/'stage/index-row-changes.json');byid={x['id']:x for x in changes};cfg=load(P/'archer/config.json')
for row in cfg['rows']:
 row['contract']=byid[row['id']]['after']['contract'];row['historical_applied_transition2']=row.pop('applied');row['applied']={'kind':'absent'}
 for expect in row['motion_expect']:
  if expect['tick']>=5:expect['state']='absent'
dump(P/'archer/config.json',cfg)
e=load(P/'expected-own-rows.json');plan=load(O/'plan.json');e['plans']=[{'path':str(O/'plan.json'),'sha256':sha(O/'plan.json')}];e['bank']={'scene':{},'index':{}};e['mission_rows']=[x['after'] for x in changes];e['static']={x['target']:x['new_sha256'] for x in plan['records'] if x['kind'] not in ['mission_index','retention']};e['static'].update(plan['protected']);e['motion_runtime']['sha256']='PENDING_REVIEWED_RUNTIME_FIX';dump(P/'expected-own-rows.json',e)
m=load(P/'manifest.json');m.update(status='PREPARED_HELD_FOR_RUNTIME_FIX_AND_INSTALL',runtime_sealed=False,correction_plan_sha256=sha(O/'plan.json'),supersedes={'packet':str(B/'archer-mounds-browser-oct25-v5'),'scope':'Archer02 applied/final retention assertions only; bank and mounds evidence remains unchanged'},expected_captures=120)
for key in ['sealed_shared','source_membership']:m.pop(key,None)
dump(P/'static-check.json',{'authored_poses':4,'contracts':5,'angles_per_pose':4,'absent_views_per_contract':8,'captures':120,'original_camera_first':True,'same_framing_for_present_and_absent':True,'clock_ticks_checked':[0,1,2,3,4,5],'tick6_production_oracle_required':True,'all_source_frames_pinned':True,'no_browser_launched':True,'runtime_fix_pending':True})
for f in [P/'archer/check.js',P/'run.mjs']:subprocess.run(['node','--check',str(f)],check=True)
for name in ['motion_expect_root.mjs','motion_expect.mjs']:
 f=P/name;text=f.read_text();text=text[text.index('import { readFile'):];text=text.replace('{ physicalPatchPose }','{ physicalPatchPose, physicalEndpointSources, validateStateDelivery }');text=text.replace('const p = physicalPatchPose(c, f.id, t);','validateStateDelivery(c); const p = physicalPatchPose(c, f.id, t);');start=text.index('    if (p.visible');end=text.index('\n  }',start)
 text=text[:start]+"    const endpoint=p.model_frame !== undefined ? f.physical.motion.model_frames[p.model_frame] : f.physical[p.endpoint];\n    const bindings=physicalEndpointSources(endpoint);\n    seq.push({tick:t,state:!bindings.length?'absent':p.model_frame!==undefined?`transition-${p.model_frame}`:p.endpoint==='initial'?'initial':'UNEXPECTED_RETAINED_APPLIED'});"+text[end:];f.write_text(text)
m['pins']={str(f):sha(f) for f in P.rglob('*') if f.is_file() and f.name!='manifest.json' and '__pycache__' not in f.parts};dump(P/'manifest.json',m);print(P)
