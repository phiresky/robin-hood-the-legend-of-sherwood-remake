(async () => {
 // Normal-editor proof of the INSTALLED Crossings03 archer01 south-path placeholder state (Emb06_FoC_EC, Tac17_FoC_EC):
 // the Mission picker imports the mission, the State preview selects the archer01 row; 3D initial and 3D final must report
 // no physical object (absent endpoints) and the static croisement03-southwest-state-assembly parts (building-102..105) must
 // be hidden in both, while they are shown again when the preview returns to Original artwork; fetched bytes are checked
 // against the pins. Captures: game camera + 3 orbit views framed on the placeholder's own footprint. Save + reload follow.
 const v=window.reviewViewport,T=window.reviewThree,cfg=window.moundsConfig;
 const e=window.moundsEvidence={checks:[],captures:[],http:[]};
 const check=(name,value,detail)=>{e.checks.push({name,pass:!!value,detail});if(!value)throw Error(name+': '+JSON.stringify(detail));};
 const progress=s=>(window.moundsProgress=window.moundsProgress||[]).push({s,t:Date.now()});
 const sleep=ms=>new Promise(r=>setTimeout(r,ms)),WAIT_MS=600000;
 const until=async(test,label)=>{progress('wait:'+label);const end=Date.now()+WAIT_MS;while(Date.now()<end){if(await test())return;await sleep(100);}throw Error('Timeout (600s wait) '+label);};
 const capture=async name=>{await sleep(400);window.scatterStage={name,time:Date.now()};await until(()=>window.scatterCaptures?.[name],name);e.captures.push(name);};
 const norm=n=>String(n??'').replace(/_/g,' ').replace(/\.\d+$/,'');
 const PARTS=['building-102','building-103','building-104','building-105'];
 // Placeholder meshes: any mesh whose ancestor chain holds a node named building-102..105 of the state assembly.
 const parts=()=>{const out=[];v.scene.traverse(o=>{if(!o.isMesh)return;for(let p=o;p;p=p.parent)if(PARTS.includes(norm(p.name))){let q=o,shown=true;while(q){if(!q.visible)shown=false;q=q.parent;}out.push({mesh:o,shown});return;}});return out;};
 const VIEWS=[['game',0],['orbit90',90],['orbit180',180],['orbit270',270]];
 let footprint=null;
 const closeups=async base=>{const {box}=footprint;const center=box.getCenter(new T.Vector3()),size=box.getSize(new T.Vector3()),span=Math.max(size.x,size.y,size.z),el=35*Math.PI/180;
  v.select?.(null);v.setPerspective(0);
  for(const [tag,az] of VIEWS){const a=az*Math.PI/180,dir=new T.Vector3(Math.sin(a)*Math.cos(el),Math.sin(el),Math.cos(a)*Math.cos(el));v.applyState(v.lookState(center.clone().addScaledVector(dir,Math.max(400,span*4)),center,Math.max(span*1.6,60)));await capture(base+'-'+tag);}};
 const obs=()=>window.observedPublicationResponses??[];
 const fetched=async(path,sha)=>{await until(()=>obs().some(r=>r.path==='/library/'+path),'fetch '+path);await Promise.all(window.observedPublicationPending);const rows=obs().filter(r=>r.path==='/library/'+path);check('Fetched pinned bytes '+path,rows.every(r=>r.sha256===sha),rows);e.http.push(...rows);};
 const sel=label=>document.querySelector(`select[aria-label="${label}"]`);
 const choose=async(label,value)=>{await until(()=>{const s=sel(label);return s&&[...s.options].some(o=>o.value===value);},'option '+label+'='+value);const s=sel(label);s.value=value;s.dispatchEvent(new Event('change',{bubbles:true}));await until(()=>sel(label)?.value===value,'selected '+label+'='+value);};
 check('Actual editor fixture available',v&&T&&cfg);
 check('Editor mounted in div#root.app.editor-app',!!document.querySelector('div#root.app.editor-app')&&document.querySelector('#root').contains(v.renderer.domElement));
 e.canvas=window.assertBoundedCanvas();check('Bounded production-layout canvas',e.canvas,e.canvas);
 await Promise.all(window.observedPublicationPending);
 const maps=obs().filter(r=>r.path==='/library/scenes/croisement03.rhlos-map.json');check('Installed map bytes',maps.length>0&&maps.every(r=>r.sha256===cfg.map_sha256),maps);
 await until(()=>parts().length>=4,'placeholder parts in the map');
 footprint={box:parts().reduce((b,p)=>b.union(new T.Box3().setFromObject(p.mesh)),new T.Box3())};
 check('Placeholder shown on the plain map',parts().every(p=>p.shown),parts().map(p=>[norm(p.mesh.name),p.shown]));
 const modeButton=()=>[...document.querySelectorAll('nav[aria-label="Editor mode"] button')].find(b=>b.textContent.trim()==='Mission');
 for(const m of cfg.rows){
  progress('mission:'+m.mission);
  await until(()=>modeButton()&&!modeButton().disabled,'Mission mode button');modeButton().click();await until(()=>modeButton()?.getAttribute('aria-pressed')==='true','Mission mode');
  await until(()=>sel('Mission'),'Mission picker');
  const opt=[...sel('Mission').options].find(o=>o.value.toLowerCase()===m.mission.toLowerCase()||o.textContent.toLowerCase().includes(m.mission.toLowerCase()));check('Mission option '+m.mission,!!opt,[...sel('Mission').options].map(o=>[o.value,o.textContent]));
  const s=sel('Mission');s.value=opt.value;s.dispatchEvent(new Event('change',{bubbles:true}));
  await until(()=>v.bindings.document()?.mission?.importedFrom&&String(v.bindings.document().mission.importedFrom).toLowerCase().includes(m.mission.toLowerCase()),'mission import '+m.mission);
  await until(()=>modeButton()?.getAttribute('aria-pressed')==='true'||(modeButton()?.click(),false),'Mission mode after import');
  await fetched('mission-states/index.json',cfg.index_sha256);
  await choose('State preview asset',m.id);await fetched(m.contract.path,m.contract.sha256);
  const hint=()=>[...document.querySelectorAll('section[aria-label="State preview"] .hint')].some(h=>h.textContent.includes('No object is present'));
  await choose('State preview view','art');for(const f of m.frames)await fetched(f.path,f.sha256);await capture('placeholder-'+m.slug+'-art');
  for(const view of ['initial','applied']){
   await choose('State preview view',view);await until(()=>hint(),'absent endpoint hint '+view);check('Absent physical endpoint '+m.id+' '+view,hint());
   await until(()=>parts().length>=4&&parts().every(p=>!p.shown),'placeholder hidden '+view);check('Placeholder hidden '+m.id+' '+view,parts().every(p=>!p.shown),parts().map(p=>[norm(p.mesh.name),p.shown]));
   await closeups('placeholder-'+m.slug+'-'+view);
  }
  check('Placeholder state reviewed '+m.id,true,{});
 }
 progress('save');
 const save=()=>[...document.querySelectorAll('button')].find(b=>b.textContent.trim().startsWith('Save'));check('Save enabled',save()&&!save().disabled);save().click();
 await until(()=>[...document.querySelectorAll('button')].some(b=>b.textContent.trim()==='Save'&&b.disabled),'saved map');
 const dir=await(await(await navigator.storage.getDirectory()).getDirectoryHandle('sherwood-level-editor')).getDirectoryHandle('maps');
 const storedMap=JSON.parse(await(await(await dir.getFileHandle('croisement03.rhlos-map.json')).getFile()).text());
 const last=cfg.rows.at(-1);check('Saved document keeps the imported mission',String(storedMap.mission?.importedFrom??'').toLowerCase().includes(last.mission.toLowerCase()),storedMap.mission?.importedFrom);
 e.reloadExpectation={mission:last.mission,id:last.id};
 return {status:'MISSION_STATES_PLAYED_AND_SAVED_RELOAD_PENDING',checks:e.checks,evidence:e};
})()
