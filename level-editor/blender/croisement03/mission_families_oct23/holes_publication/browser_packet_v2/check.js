(async () => {
 // Normal-editor proof of the INSTALLED Crossings03 leaf-covered hole mission states (terrain cut v4 + sealed wells). For every mission the Mission picker
 // imports the mission; for every one of its hole rows the State preview selects the row, shows Original artwork,
 // 3D initial (leaf-covered trap) and 3D final (revealed pit through the terrain cut), and every fetched index/contract/model/frame byte is checked
 // against the published pins. Rows listed in cfg.closeups are captured framed on the focused site's hole endpoint nodes at the
 // game camera and from 7 orbit views (45 deg steps, 35 deg elevation), with a see-through probe in every revealed view. The last import is saved to the disposable profile (OPFS) for the
 // reload proof. Every inner wait is bounded at 600 s. Lists/selects are re-queried after every selection.
 const v=window.reviewViewport,T=window.reviewThree,cfg=window.moundsConfig;
 const e=window.moundsEvidence={checks:[],captures:[],http:[],probes:[]};
 const check=(name,value,detail)=>{e.checks.push({name,pass:!!value,detail});if(!value)throw Error(name+': '+JSON.stringify(detail));};
 const progress=s=>(window.moundsProgress=window.moundsProgress||[]).push({s,t:Date.now()});
 const sleep=ms=>new Promise(r=>setTimeout(r,ms)),WAIT_MS=600000;
 const until=async(test,label)=>{progress('wait:'+label);const end=Date.now()+WAIT_MS;while(Date.now()<end){if(await test())return;await sleep(100);}throw Error('Timeout (600s wait) '+label);};
 const capture=async name=>{await sleep(400);window.scatterStage={name,time:Date.now()};await until(()=>window.scatterCaptures?.[name],name);e.captures.push(name);};
 const norm=n=>String(n??'').replace(/_/g,' ').replace(/\.\d+$/,'');
 // v2 fix: a glTF node with several primitives loads as a Group carrying the node name whose child Meshes carry the
 // mesh-definition name ("Organic closed leaf clump ... / exact complementary export"), so the match is on the mesh OR any
 // ancestor. The 67 initial leaf-clump nodes and the single applied receiver node are counted explicitly.
 const isMound=n=>n==='Leaf-covered trap initial'||n==='Leaf-covered trap applied';
 const moundNode=o=>{for(let p=o;p;p=p.parent)if(isMound(norm(p.name)))return p;return null;};
 // Holes: the aperture preview builds one THREE.Group per site, named by the site id (hole-NN), holding that site's
 // endpoint clones; only meshes under the focused site's visible group are counted and framed (frame-agnostic).
 const siteGroups=site=>{const out=[];v.scene.traverse(o=>{if(norm(o.name)===site){let p=o,shown=true;while(p){if(!p.visible)shown=false;p=p.parent;}if(shown)out.push(o);}});return out;};
 const moundBox=(site)=>{const box=new T.Box3(),nodes=new Set();let meshes=0;v.scene.updateMatrixWorld(true);for(const g of siteGroups(site))g.traverse(o=>{if(!o.isMesh||!o.visible)return;const n=moundNode(o);if(!n)return;let p=o,shown=true;while(p){if(!p.visible)shown=false;p=p.parent;}if(!shown)return;box.union(new T.Box3().setFromObject(o));nodes.add(n.uuid);meshes++;});return meshes?{box,found:nodes.size,meshes,groups:siteGroups(site).length}:null;};
 const visibleNames=()=>{const out=new Set();v.scene.traverse(o=>{if(o.isMesh&&o.visible)out.add(norm(o.name)+' <- '+norm(o.parent?.name));});return [...out].slice(0,40);};
 const VIEWS=[['game',0],['orbit45',45],['orbit90',90],['orbit135',135],['orbit180',180],['orbit225',225],['orbit270',270],['orbit315',315]];
 // See-through probe v2 (packet v1 re-rendered offscreen with v.camera and counted 950 "sentinel" pixels at hole-00
 // orbit45 that never appear in the editor's own frame - that capture shows terrain and pit there). v2 measures the
 // editor's REAL frame: the scene background is set to magenta, the editor's own animation loop renders it with its active
 // camera and normal render path, a screenshot is taken, the background is restored, and run.mjs counts magenta pixels inside
 // the pit's projected rectangle. Magenta components touching the rectangle border are outside the pit (e.g. off-map void at
 // map-edge sites) and are reported but not failed; any magenta component enclosed inside the rectangle is see-through.
 const frames=n=>new Promise(r=>{let k=0;const f=()=>{if(++k>=n)r();else requestAnimationFrame(f);};requestAnimationFrame(f);});
 const probeShot=async(name,box)=>{const cam=v.activeCamera(),el=v.renderer.domElement.getBoundingClientRect();
  let x0=1e9,y0=1e9,x1=-1e9,y1=-1e9;for(const cx of[box.min.x,box.max.x])for(const cy of[box.min.y,box.max.y])for(const cz of[box.min.z,box.max.z]){const p=new T.Vector3(cx,cy,cz).project(cam);const sx=el.left+(p.x+1)/2*el.width,sy=el.top+(1-p.y)/2*el.height;x0=Math.min(x0,sx);x1=Math.max(x1,sx);y0=Math.min(y0,sy);y1=Math.max(y1,sy);}
  const bg=v.scene.background;v.scene.background=new T.Color(1,0,1);await frames(4);await capture(name);v.scene.background=bg;await frames(3);
  const rect=[Math.max(el.left,x0),Math.max(el.top,y0),Math.min(el.right,x1),Math.min(el.bottom,y1)];e.probes.push({capture:name,rect,dpr:devicePixelRatio});check('Probe rectangle on canvas '+name,rect[2]-rect[0]>20&&rect[3]-rect[1]>20,rect);};
 const closeups=async(base,site,nodesExpected,probe=false)=>{
  try{await until(()=>moundBox(site),'hole nodes in scene for '+base);}catch(err){throw Error(err.message+' visible='+JSON.stringify(visibleNames()));}
  const {box,found,meshes,groups}=moundBox(site);check('Hole endpoint node count '+base,found===nodesExpected&&groups===1,{found,meshes,groups,nodesExpected});const center=box.getCenter(new T.Vector3()),size=box.getSize(new T.Vector3()),span=Math.max(size.x,size.y,size.z),el=35*Math.PI/180;
  check('Hole framed at its site '+base,span>0&&span<400,{found,center:center.toArray(),size:size.toArray(),site});
  v.select?.(null);v.setPerspective(0);
  for(const [tag,az] of VIEWS){const a=az*Math.PI/180,dir=new T.Vector3(Math.sin(a)*Math.cos(el),Math.sin(el),Math.cos(a)*Math.cos(el));
   v.applyState(v.lookState(center.clone().addScaledVector(dir,Math.max(400,span*4)),center,Math.max(span*1.6,60)));await capture(base+'-'+tag);
   if(probe)await probeShot(base+'-'+tag+'-probe',box);}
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
   if(close){v.select?.(null);await capture('hole-'+m.slug+'-art');}
   await choose('State preview view','initial');await fetched(m.initial.model,m.initial.model_sha256);await fetched(m.aperture.path,m.aperture.sha256);await fetched(m.receiver.model,m.receiver.model_sha256);check('Initial hole present '+m.id,!hint());
   if(close)await closeups('hole-'+m.slug+'-initial',m.site,cfg.initial_nodes);
   await choose('State preview view','applied');await fetched(m.applied.model,m.applied.model_sha256);check('Revealed hole present '+m.id,!hint());
   if(close)await closeups('hole-'+m.slug+'-applied',m.site,cfg.applied_nodes,true);
   check('Hole state reviewed '+m.id,true,{site:m.site});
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
