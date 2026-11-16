"""Prepare one canonical browser admission with bank and mission-family save/reload scopes."""
from pathlib import Path
import json,hashlib,shutil,sys,subprocess,numpy as np
WT=Path(__file__).resolve().parents[4];B=WT/'level-editor/work/active/croisement03/recovery-oct12-v1';F=B/'mission-families-oct23-v2';P=B/'bank-archer-mounds-browser-oct25-v1';P.mkdir(exist_ok=False);ROOT=Path('/home/phire/data/dev/2026/robin-hood-the-legend-of-sherwood');LIB=ROOT/'level-editor/library';sha=lambda p:hashlib.sha256(Path(p).read_bytes()).hexdigest();load=lambda p:json.loads(Path(p).read_text());dump=lambda p,v:Path(p).write_text(json.dumps(v,indent=2)+'\n')
sources={'bank':B/'bank-publication-bank-oct24-v1/browser-packet-v3','archer':F/'archer-publication-v1/browser-packet-v2','mounds':F/'mounds-06-00-publication-v1/browser-packet-v1'}
for name,src in sources.items():
 d=P/name;d.mkdir()
 for f in ['editor.tsx','index.html','observe-library.js','check.js','reload-check.js']:shutil.copy2(src/f,d/f)
for n in ['protocol.py','vite.nowatch.config.mjs','admit.py']:shutil.copy2(sources['bank']/n,P/n)
shutil.copy2(sources['bank']/'index.html',P/'index.html')
# Root entry is readiness only; the runner navigates to each normal-editor fixture.
(P/'index.html').write_text('<!doctype html><title>Grouped C3 proof</title><p>Root-admitted grouped browser proof</p>')
plans=[B/'bank052-publication-oct25-v2/root-transaction/plan.json',F/'archer02-publication-v1/plan.json',F/'mounds-06-00-publication-v1/plan.json'];bp,ap,mp=map(load,plans)
bank=load(sources['bank']/'config.json');bank['assets']={k:v for k,v in bank['assets'].items() if k=='croisement03-group-052'};ex=load(B/'bank052-publication-oct25-v2/expected-install.json')['assets']['croisement03-group-052'];bank['assets']['croisement03-group-052'].update(ex);bank['insertions']=[{'asset':'croisement03-group-052','x':1600}];bank['map_sha256']=bank['catalog_sha256']='SET_AT_SEAL';dump(P/'bank/config.json',bank)
mc=load(sources['mounds']/'config.json');mc['map_sha256']=mc['index_sha256']='SET_AT_SEAL';dump(P/'mounds/config.json',mc)
sys.path.insert(0,str(F/'tools'));import glbio
A=F/'archer02-publication-v1';st=load(A/'stage/contracts.json');rowsin=st['families']['archer02']['index_rows_proposed'];motion_script=(sources['archer']/'motion_expect.mjs').read_text().replace(str(ROOT/'level-editor/shared/src/state-delivery.ts'),str(WT/'level-editor/shared/src/state-delivery.ts'));(P/'motion_expect.mjs').write_text(motion_script);contracts=[str(A/'stage/library'/r['contract']['path']) for r in rowsin];motion=json.loads(subprocess.run(['node',str(P/'motion_expect.mjs'),*contracts],check=True,capture_output=True,text=True).stdout)
def center(path):
 d,b=glbio.load(path);x=np.concatenate([t[3].reshape(-1,3) for t in glbio.triangles(d,b,0)]);return (x.min(0)+x.max(0))/2
rows=[]
for r in rowsin:
 path=A/'stage/library'/r['contract']['path'];c=load(path);f=c['families'][0];pid=f['patch_ids'][0];ps=next(x for x in c['native']['patch_states'] if x['id']==pid)
 def bind(b):return {'model':b['model'],'model_sha256':b['model_sha256'],'position':b['position'],'center':(np.array(b['position'])+center(A/'stage/library'/b['model'])).tolist()}
 rows.append({'id':r['id'],'family':'archer02','mission':r['mission'],'slug':('archer02-'+r['mission']+'-'+pid.split('-')[-1]).lower().replace('_','-'),'contract':r['contract'],'frames':[{'path':x['path'],'sha256':x['sha256']} for x in ps['initial']+ps['transition']],'initial':bind(f['physical']['initial'][0]),'applied':bind(f['physical']['applied'][0]),'motion_frames':[bind(x[0]) for x in f['physical']['motion']['model_frames']],'motion_expect':motion[str(path)],'placeholder_hidden':False,'placeholder_parts':[]})
ac=load(sources['archer']/'config.json');ac.update(rows=rows,map_sha256='SET_AT_SEAL',index_sha256='SET_AT_SEAL',closeups=[r['id'] for r in rows]);dump(P/'archer/config.json',ac)
# Freeze expected own rows and all non-shared publication records. Shared whole-file bytes are pinned only at seal.
static={};proofs={}
for plan in [bp,ap,mp]:
 for r in plan['records']:
  if r['new_sha256'] not in [None,'SET_AT_SEAL']:static[r['target']]=r['new_sha256']
 for k,h in plan.get('protected',{}).items():static[k]=h
for cfg in [ac,mc]:
 for r in cfg['rows']:
  static[str(LIB/r['contract']['path'])]=r['contract']['sha256']
  for model in [r['initial'],r['applied'],*r.get('motion_frames',[])]:static[str(LIB/model['model'])]=model['model_sha256']
  for fr in r['frames']:static[str(LIB/fr['path'])]=fr['sha256']
mission_rows=load(A/'stage/index-rows.json')['entries']+mp['index_rows'];dump(P/'expected-own-rows.json',{'static':static,'bank':bp['rows_only'],'mission_rows':mission_rows,'plans':[{'path':str(p),'sha256':sha(p)} for p in plans],'motion_runtime':{'path':str(ROOT/'level-editor/shared/src/state-delivery.ts'),'sha256':sha(WT/'level-editor/shared/src/state-delivery.ts')}})
# One browser, one disposable profile, three independent fixture scopes, explicit terminal handshakes.
s=(sources['bank']/'run.mjs').read_text();s=s.replace("`${process.argv[2]}/@fs/${packet}/index.html`","`${process.argv[2]}/@fs/${packet}/bank/index.html`");s=s.replace("const script = await readFile(join(packet, filename), 'utf8');","const script = await readFile(join(packet, filename), 'utf8');")
start=s.index('  await ready();\n  const config =');end=s.index('\n} catch (error)',start)
s=s[:start]+'''  const phases=[
    {name:'bank',global:'c03BankConfig',reload:'c03BankReloadExpectation',key:'c03-bank-reopen',status:'LOAD_VIEWS_INSERT_SAVE_EXECUTED_PENDING_RELOAD'},
    {name:'archer',global:'moundsConfig',reload:'moundsReloadExpectation',key:'mounds-reopen',status:'MISSION_STATES_PLAYED_AND_SAVED_RELOAD_PENDING'},
    {name:'mounds',global:'mounds0600Config',reload:'mounds0600ReloadExpectation',key:'mounds-0600-reopen',status:'MISSION_STATES_PLAYED_AND_SAVED_RELOAD_PENDING'}];
  const completed=[];
  for (const phase of phases) {
    if (phase.name!=='bank') { await command('Page.navigate',{url:`${process.argv[2]}/@fs/${packet}/${phase.name}/index.html`}); }
    await ready();
    const config=await readFile(join(packet,phase.name,'config.json'),'utf8');
    await ev(`window[${JSON.stringify(phase.global)}]=${config};`);
    const result=await run(phase.name+'/check.js',phase.name+'-interaction-proof');
    if(result.status!==phase.status)throw Error(phase.name+' interaction handshake incomplete: '+result.status);
    await ev(`sessionStorage.setItem(${JSON.stringify(phase.key)},'true')`);
    await command('Page.reload');await ready();
    await ev(`window[${JSON.stringify(phase.global)}]=${config};window[${JSON.stringify(phase.reload)}]=${JSON.stringify(result.evidence.reloadExpectation)};`);
    const reload=await run(phase.name+'/reload-check.js',phase.name+'-reload-proof');
    if(reload.status!=='RELOAD_EXECUTED_PENDING_VISUAL_REVIEW')throw Error(phase.name+' reload handshake incomplete: '+reload.status);
    const own=[...result.checks,...reload.checks];if(own.some(c=>!c.pass))throw Error(phase.name+' failed assertions');
    checks.push(...own);completed.push({phase:phase.name,interaction:result.status,reload:reload.status,checks:own.length,captures:[...result.evidence.captures,...reload.captures]});
    await writeFile(join(output,'completed-scopes.json'),JSON.stringify(completed,null,2)+'\\n');
  }
  await writeFile(join(output,'browser-errors.json'),JSON.stringify(errors,null,2)+'\\n');
  if(errors.length)throw Error('Browser emitted errors');
  if(completed.length!==3)throw Error('Missing scope completion');
  const proof={status:'PASS_C3_BANK052_ARCHER02_MOUNDS0600_GROUPED_SAVE_RELOAD',completion_handshake:true,completed,checks:checks.length,failed:checks.filter(c=>!c.pass).length,canonical_library:manifest.library,disposable_profile_only:true,visual_review_pending:true,whole_map_complete:false};
  await writeFile(join(output,'proof.json'),JSON.stringify(proof,null,2)+'\\n');console.log(proof.status);
'''+s[end:];(P/'run.mjs').write_text(s)
# Copy protocol entrypoint but use own-row verifier with the multi-plan manifest.
s=(P/'admit.py').read_text();start=s.index(" conf=json.loads((BASE/'config.json')");end=s.index(" if cfg.get('source_membership'):",start);s=s[:start]+s[end:];(P/'admit.py').write_text(s)
manifest={'status':'PREPARED_UNSEALED_NOT_LAUNCHED','root':str(ROOT),'library':str(LIB),'pool':str(ROOT/'level-editor/work/needs-review/lincoln-refinement/render-slots'),'port':5897,'profile_parent':str(ROOT/'.cache'),'plan':str(plans[0]),'plan_sha256':sha(plans[0]),'pins':{},'runtime_sealed':False,'vite_config':str(P/'vite.nowatch.config.mjs'),'source_directories':['level-editor/app/src','level-editor/shared/src'],'scope':'One browser admission; bank052 source/orbit/selection/insertion/save/reload, all five archer02 states and clock ticks/source/orbits/save/reload, both mounds initial/final/source/orbits/save/reload; semantic owned-row guards before shared-byte sealing','limits':['No canonical save, disposable OPFS only','Root visual review required','Finite bank residual visibility limitations remain']};dump(P/'manifest.json',manifest);print(P)
