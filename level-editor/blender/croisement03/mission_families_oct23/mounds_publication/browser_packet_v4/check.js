(async () => {
 // Normal-editor proof of the INSTALLED Crossings03 hiding-mound mission states. For every mission the Mission picker
 // imports the mission; for every one of its mound rows the State preview selects the row, shows Original artwork,
 // 3D initial (leaf mound) and 3D final (leaf scatter), and every fetched index/contract/model/frame byte is checked
 // against the published pins. Rows listed in cfg.closeups are captured framed on the mound's own glTF nodes at the
 // game camera and from orbit 90/180/270 (35 deg). The last import is saved to the disposable profile (OPFS) for the
 // reload proof. Every inner wait is bounded at 600 s. Lists/selects are re-queried after every selection.
 const v=window.reviewViewport,T=window.reviewThree,cfg=window.moundsConfig;
 const e=window.moundsEvidence={checks:[],captures:[],http:[]};
 const check=(name,value,detail)=>{e.checks.push({name,pass:!!value,detail});if(!value)throw Error(name+': '+JSON.stringify(detail));};
 const progress=s=>(window.moundsProgress=window.moundsProgress||[]).push({s,t:Date.now()});
 const sleep=ms=>new Promise(r=>setTimeout(r,ms)),WAIT_MS=600000;
 const until=async(test,label)=>{progress('wait:'+label);const end=Date.now()+WAIT_MS;while(Date.now()<end){if(await test())return;await sleep(100);}throw Error('Timeout (600s wait) '+label);};
 const capture=async name=>{await sleep(400);window.scatterStage={name,time:Date.now()};await until(()=>window.scatterCaptures?.[name],name);e.captures.push(name);};
 const norm=n=>String(n??'').replace(/_/g,' ').replace(/\.\d+$/,'');
 // v2 fix: a glTF node with several primitives loads as a Group carrying the node name whose child Meshes carry the
 // mesh-definition name ("Organic closed leaf clump ... / exact complementary export"), so the match is on the mesh OR any
 // ancestor. The 67 initial leaf-clump nodes and the single applied receiver node are counted explicitly.
 const isMound=n=>/^site-02 Leaf clump \d+$/.test(n)||n==='Leaf receiver (C03 native last transition frame)';
 const moundNode=o=>{for(let p=o;p;p=p.parent)if(isMound(norm(p.name)))return p;return null;};
 const moundBox=()=>{const box=new T.Box3(),nodes=new Set();let meshes=0;v.scene.updateMatrixWorld(true);v.scene.traverse(o=>{if(!o.isMesh||!o.visible)return;const n=moundNode(o);if(!n)return;let p=o,shown=true;while(p){if(!p.visible)shown=false;p=p.parent;}if(shown){box.union(new T.Box3().setFromObject(o));nodes.add(n.uuid);meshes++;}});return meshes?{box,found:nodes.size,meshes}:null;};
 const visibleNames=()=>{const out=new Set();v.scene.traverse(o=>{if(o.isMesh&&o.visible)out.add(norm(o.name)+' <- '+norm(o.parent?.name));});return [...out].slice(0,40);};
 const VIEWS=[['game',0],['orbit90',90],['orbit180',180],['orbit270',270]];
 const closeups=async(base,expect,nodesExpected)=>{
  try{await until(()=>moundBox(),'mound nodes in scene for '+base);}catch(err){throw Error(err.message+' visible='+JSON.stringify(visibleNames()));}
  const {box,found,meshes}=moundBox();check('Mound node count '+base,found===nodesExpected,{found,meshes,nodesExpected});const center=box.getCenter(new T.Vector3()),size=box.getSize(new T.Vector3()),span=Math.max(size.x,size.y,size.z),el=35*Math.PI/180;
  check('Mound framed at its site '+base,span>0&&span<400&&Math.abs(center.x-expect[0])<2&&Math.abs(center.z-expect[2])<2,{found,center:center.toArray(),size:size.toArray(),expect});
  v.select?.(null);v.setPerspective(0);
  for(const [tag,az] of VIEWS){const a=az*Math.PI/180,dir=new T.Vector3(Math.sin(a)*Math.cos(el),Math.sin(el),Math.cos(a)*Math.cos(el));
   v.applyState(v.lookState(center.clone().addScaledVector(dir,Math.max(400,span*4)),center,Math.max(span*1.6,60)));await capture(base+'-'+tag);}
 };
 const obs=()=>window.observedPublicationResponses??[];
 const fetched=async(path,sha)=>{await until(()=>obs().some(r=>r.path==='/library/'+path),'fetch '+path);await Promise.all(window.observedPublicationPending);const rows=obs().filter(r=>r.path==='/library/'+path);check('Fetched pinned bytes '+path,rows.every(r=>r.sha256===sha),rows);e.http.push(...rows);};
 const sel=label=>document.querySelector(`select[aria-label="${label}"]`);
 const choose=async(label,value)=>{await until(()=>{const s=sel(label);return s&&[...s.options].some(o=>o.value===value);},'option '+label+'='+value);const s=sel(label);s.value=value;s.dispatchEvent(new Event('change',{bubbles:true}));await until(()=>sel(label)?.value===value,'selected '+label+'='+value);};
 check('Actual editor fixture available',v&&T&&cfg);
 check('Editor mounted in div#root.app.editor-app',!!document.querySelector('div#root.app.editor-app')&&document.querySelector('#root').contains(v.renderer.domElement));
 e.canvas=window.assertBoundedCanvas();check('Bounded production-layout canvas',e.canvas,e.canvas);
 await Promise.all(window.observedPublicationPending);
 const maps=obs().filter(r=>r.path==='/library/scenes/croisement03.rhlos-map.json');check('Installed map bytes',maps.length>0&&maps.every(r=>r.sha256===cfg.map_sha256),maps);
 const modeButton=()=>[...document.querySelectorAll('nav[aria-label="Editor mode"] button')].find(b=>b.textContent.trim()==='Mission');
 const missions=[...new Set(cfg.rows.map(r=>r.mission))];
 for(const mission of missions){
  progress('mission:'+mission);
  await until(()=>modeButton()&&!modeButton().disabled,'Mission mode button');modeButton().click();await until(()=>modeButton()?.getAttribute('aria-pressed')==='true','Mission mode');
  await until(()=>sel('Mission'),'Mission picker');
  const opt=[...sel('Mission').options].find(o=>o.value.toLowerCase()===mission.toLowerCase()||o.textContent.toLowerCase().includes(mission.toLowerCase()));check('Mission option '+mission,!!opt,[...sel('Mission').options].map(o=>[o.value,o.textContent]));
  const s=sel('Mission');s.value=opt.value;s.dispatchEvent(new Event('change',{bubbles:true}));
  await until(()=>v.bindings.document()?.mission?.importedFrom&&String(v.bindings.document().mission.importedFrom).toLowerCase().includes(mission.toLowerCase()),'mission import '+mission);
  await until(()=>modeButton()?.getAttribute('aria-pressed')==='true'||(modeButton()?.click(),false),'Mission mode after import');
  await fetched('mission-states/index.json',cfg.index_sha256);
  for(const m of cfg.rows.filter(r=>r.mission===mission)){
   await choose('State preview asset',m.id);
   await fetched(m.contract.path,m.contract.sha256);
   const hint=()=>[...document.querySelectorAll('section[aria-label="State preview"] .hint')].some(h=>h.textContent.includes('No object is present'));
   const close=cfg.closeups.includes(m.id);
   await choose('State preview view','art');for(const f of m.frames)await fetched(f.path,f.sha256);
   if(close){v.select?.(null);await capture('mound-'+m.slug+'-art');}
   await choose('State preview view','initial');await fetched(m.initial.model,m.initial.model_sha256);check('Initial mound present '+m.id,!hint());
   if(close)await closeups('mound-'+m.slug+'-initial',m.expect_center.initial,cfg.initial_nodes);
   await choose('State preview view','applied');await fetched(m.applied.model,m.applied.model_sha256);check('Final scatter present '+m.id,!hint());
   if(close)await closeups('mound-'+m.slug+'-applied',m.expect_center.applied,cfg.applied_nodes);
   check('Mound state reviewed '+m.id,true,{site:m.site});
  }
 }
 progress('save');
 const save=()=>[...document.querySelectorAll('button')].find(b=>b.textContent.trim().startsWith('Save'));check('Save enabled',save()&&!save().disabled);save().click();
 await until(()=>[...document.querySelectorAll('button')].some(b=>b.textContent.trim()==='Save'&&b.disabled),'saved map');
 const dir=await(await(await navigator.storage.getDirectory()).getDirectoryHandle('sherwood-level-editor')).getDirectoryHandle('maps');
 const storedMap=JSON.parse(await(await(await dir.getFileHandle('croisement03.rhlos-map.json')).getFile()).text());
 const last=cfg.rows.filter(r=>r.mission===missions.at(-1)).at(-1);check('Saved document keeps the imported mission',String(storedMap.mission?.importedFrom??'').toLowerCase().includes(last.mission.toLowerCase()),storedMap.mission?.importedFrom);
 e.reloadExpectation={mission:last.mission,id:last.id};
 return {status:'MISSION_STATES_PLAYED_AND_SAVED_RELOAD_PENDING',checks:e.checks,evidence:e};
})()
