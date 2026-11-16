(async () => {
 // Post-install normal-editor proof of the 8 Croisement03 Tree02-09 wood assets: stored pins, 13 baseline groups
 // retired, group 012 kept, canopy bindings intact, descriptors/parts/triangles, UI selection, two close-ups per tree,
 // only installed bytes fetched, then one palette insertion + pose edit + Save to OPFS with stored-document checks.
 // Every wait is bounded (600 s); the run.mjs stage budget is 900 s.
 const v=window.reviewViewport,T=window.reviewThree,cfg=window.c03TreesConfig;
 const e=window.c03TreesEvidence={checks:[],captures:[],selection:[],triangles:{},http:[],inserted:[]};
 const check=(name,value,detail)=>{e.checks.push({name,pass:!!value,detail});if(!value)throw Error(name+': '+JSON.stringify(detail));};
 const sleep=ms=>new Promise(r=>setTimeout(r,ms));
 const until=async(test,label)=>{const end=Date.now()+600000;while(Date.now()<end){if(await test())return;await sleep(100);}throw Error('Timeout (600s wait) '+label);};
 const capture=async name=>{window.scatterStage={name,time:Date.now()};await until(()=>window.scatterCaptures?.[name],name);e.captures.push(name);};
 const stable=x=>Array.isArray(x)?x.map(stable):x&&typeof x==='object'?Object.fromEntries(Object.keys(x).sort().map(k=>[k,stable(x[k])])):x,same=(a,b)=>JSON.stringify(stable(a))===JSON.stringify(stable(b));
 const FIELDS=['id','model','model_sha256','descriptor','descriptor_sha256'],stored=r=>Object.fromEntries(FIELDS.map(k=>[k,r?.[k]]));
 check('Actual editor fixture available',v&&T&&cfg);
 e.canvas=window.assertBoundedCanvas();check('Bounded production-layout canvas',e.canvas,e.canvas);
 const initial=structuredClone(v.bindings.document());
 check('Exact map group and part counts',initial.groups.length===cfg.expected_counts.groups&&initial.objects.length===cfg.expected_counts.objects,{groups:initial.groups.length,objects:initial.objects.length,expected:cfg.expected_counts});
 for(const id of cfg.retired){check('Retired baseline group absent '+id,!initial.groups.some(g=>g.id===id.replace('croisement03-',''))&&!(initial.assetSources??[]).some(r=>r.id===id),id);}
 const kept=(initial.assetSources??[]).filter(r=>r.id==='croisement03-group-012');check('Group 012 keeps its baseline visual',kept.length===1&&same(stored(kept[0]),cfg.group012)&&initial.groups.some(g=>g.id==='group-012'),kept.map(stored));
 for(const id of cfg.canopy){check('Canopy binding still placed '+id,(initial.assetSources??[]).some(r=>r.id===id)&&initial.groups.some(g=>g.id===id),id);}
 for(const[id,pin]of Object.entries(cfg.assets)){const refs=(initial.assetSources??[]).filter(r=>r.id===id);check('Installed stored pins '+id,refs.length===1&&same(stored(refs[0]),{id,model:pin.model,model_sha256:pin.model_sha256,descriptor:pin.descriptor,descriptor_sha256:pin.descriptor_sha256}),refs.map(stored));}
 await until(()=>{const d=v.scenery?.descriptors;return d&&Object.keys(cfg.assets).every(id=>d.get(id));},'descriptors loaded');
 const el=initial.camera.elevation_deg*Math.PI/180;
 for(const[id,pin]of Object.entries(cfg.assets)){
  const d=v.scenery.descriptors.get(id);check('Descriptor parts '+id,same(d.parts.map(p=>p.node),pin.parts)&&d.gameplay?.collision===pin.collision,d.parts.map(p=>p.node));
  const group=initial.groups.find(g=>g.id===id);check('Placement '+id,group&&same(group.transform,pin.placement),group?.transform);
  const parts=initial.objects.filter(p=>p.group===id);check('Part membership '+id,same(parts.map(p=>p.node).sort(),pin.parts.map(n=>`asset:${id}:${n}`).sort()),parts.map(p=>p.node));
  const wrapper=v.groupViews.get(id)?.wrapper;check('Group view '+id,!!wrapper);
  await until(()=>{wrapper.updateWorldMatrix(true,true);return !new T.Box3().setFromObject(wrapper).isEmpty();},'geometry '+id);
  let triangles=0,meshes=0;wrapper.traverse(o=>{if(o.isMesh){meshes++;triangles+=(o.geometry.index?.count??o.geometry.attributes.position.count)/3;}});e.triangles[id]={triangles,meshes};
  check('Exact installed triangles (wood only, crown policy W) '+id,triangles===pin.triangles,e.triangles[id]);
  const titled=()=>[...document.querySelectorAll('.object-list li.depth-0')].filter(r=>r.title===(group.name??group.id));let rowIndex=-1;
  for(const[i,c]of titled().entries()){c.scrollIntoView({block:'center'});c.click();await sleep(200);if(v.bindings.selection()?.kind==='group'&&v.bindings.selection()?.id===id){rowIndex=i;break;}}
  check('Group selected by UI '+id,rowIndex>=0,{rows:titled().length});
  const groupRow=()=>titled()[rowIndex];groupRow().querySelector('.chev-btn').click();
  const children=()=>{const r=[];for(let x=groupRow().nextElementSibling;x?.classList.contains('depth-1');x=x.nextElementSibling)r.push(x);return r;};
  await until(()=>children().length===parts.length,'expanded parts '+id);
  for(const part of parts){const r=children().find(r=>r.title===(part.name??part.id));check('Part UI row '+part.id,!!r);r.click();await until(()=>v.bindings.selection()?.id===part.id,'part selection '+part.id);e.selection.push({group:id,part:part.id});}
  groupRow().querySelector('.chev-btn').click();v.select(null);v.setPerspective(0);
  const box=new T.Box3().setFromObject(wrapper),center=box.getCenter(new T.Vector3()),size=box.getSize(new T.Vector3());
  for(const[label,turn]of[['native',0],['orbit90',Math.PI/2]]){const dir=new T.Vector3(Math.sin(turn)*Math.cos(el),Math.sin(el),Math.cos(turn)*Math.cos(el));
   v.applyState(v.lookState(center.clone().addScaledVector(dir,Math.max(400,size.length()*2)),center,Math.max(size.x,size.y,size.z)*.75));await sleep(400);await capture('c03-'+id.replace('croisement03-','')+'-'+label);}
 }
 await Promise.all(window.observedPublicationPending??[]);const obs=window.observedPublicationResponses??[];
 for(const[id,pin]of Object.entries(cfg.assets)){const want={['/library/'+pin.model]:pin.model_sha256,['/library/'+pin.descriptor]:pin.descriptor_sha256};
  const rows=obs.filter(r=>r.path.startsWith('/library/3d-assets/croisement03/'+id+'/'));check('Fetched bytes are installed pins '+id,rows.length>0&&rows.every(r=>want[r.path]===r.sha256)&&rows.some(r=>r.path==='/library/'+pin.model),rows);e.http.push(...rows);}
 for(const id of cfg.retired){check('Retired model not fetched '+id,!obs.some(r=>r.path==='/library/3d-assets/croisement03/'+id+'/model.glb'),id);}
 check('Installed catalog bytes',obs.some(r=>r.path==='/library/3d-assets/index.json')&&obs.filter(r=>r.path==='/library/3d-assets/index.json').every(r=>r.sha256===cfg.catalog_sha256),null);
 check('Installed map bytes',obs.some(r=>r.path==='/library/scenes/croisement03.rhlos-map.json')&&obs.filter(r=>r.path==='/library/scenes/croisement03.rhlos-map.json').every(r=>r.sha256===cfg.map_sha256),null);
 check('Document unchanged by review',same(v.bindings.document().groups,initial.groups)&&same(v.bindings.document().objects,initial.objects),null);
 // Palette insertion + pose edit + Save (trio v5 flow).
 for(const item of cfg.insertions){
  const search=document.querySelector('[aria-label="Find assets"]'),source=document.querySelector('[aria-label="Source level"]');check('Palette filter controls',search&&source);
  source.value='Croisement03';source.dispatchEvent(new Event('change',{bubbles:true}));search.value=item.asset;search.dispatchEvent(new Event('input',{bubbles:true}));
  await until(()=>document.querySelector(`[data-asset-id="${item.asset}"]`),'palette '+item.asset);
  const card=document.querySelector(`[data-asset-id="${item.asset}"]`);card.scrollIntoView({block:'center'});
  await until(()=>card.querySelector('canvas')&&!card.querySelector('.preview-status')?.textContent,'palette preview '+item.asset);await capture('c03-palette-'+item.asset.replace('croisement03-',''));
  const before=new Set(v.bindings.document().groups.map(g=>g.id));const add=card.querySelector('button[aria-label^="Add "]');check('Palette insertion enabled '+item.asset,add&&!add.disabled);add.click();
  await until(()=>v.bindings.document().groups.length===before.size+1,'insert '+item.asset);
  const inserted=v.bindings.document().groups.find(g=>!before.has(g.id));check('Unique inserted group '+item.asset,!!inserted);
  const input=document.querySelector('.object-detail .transform-fields input[aria-label="X"]');check('Inserted X editor '+item.asset,!!input);input.value=String(item.x);input.dispatchEvent(new Event('change',{bubbles:true}));
  await until(()=>v.bindings.document().groups.find(g=>g.id===inserted.id)?.transform.dx===item.x,'pose '+item.asset);
  const kids=v.bindings.document().objects.filter(p=>p.group===inserted.id);check('Inserted exact parts '+item.asset,same(kids.map(p=>p.node.split(':').at(-1)).sort(),[...cfg.assets[item.asset].parts].sort()),kids.map(p=>p.node));
  e.inserted.push({asset:item.asset,id:inserted.id,x:item.x});
 }
 const changed=structuredClone(v.bindings.document());
 check('Original groups unchanged after insertion',same(changed.groups.filter(g=>initial.groups.some(o=>o.id===g.id)),initial.groups));
 check('Original objects unchanged after insertion',same(changed.objects.filter(p=>initial.objects.some(o=>o.id===p.id)),initial.objects));
 const save=[...document.querySelectorAll('button')].find(b=>b.textContent.trim().startsWith('Save'));check('Save enabled',save&&!save.disabled);save.click();
 await until(()=>[...document.querySelectorAll('button')].some(b=>b.textContent.trim()==='Save'&&b.disabled),'saved map');
 const maps=await(await(await navigator.storage.getDirectory()).getDirectoryHandle('sherwood-level-editor')).getDirectoryHandle('maps');
 const storedMap=JSON.parse(await(await(await maps.getFileHandle('croisement03.rhlos-map.json')).getFile()).text());
 check('Stored installed placements preserved',cfg.stage_placement_ids.every(id=>storedMap.placements.some(p=>p.id===id)),null);
 for(const[id,pin]of Object.entries(cfg.assets)){const r=storedMap.assetSources.find(x=>x.id===id);check('Stored pins '+id,r&&same(stored(r),{id,model:pin.model,model_sha256:pin.model_sha256,descriptor:pin.descriptor,descriptor_sha256:pin.descriptor_sha256}),stored(r));}
 for(const id of cfg.retired)check('Stored map has no retired group '+id,!storedMap.assetSources.some(r=>r.id===id)&&!storedMap.placements.some(p=>p.assets.includes(id)),id);
 for(const item of e.inserted)check('Stored inserted pose '+item.asset,storedMap.placements.some(p=>p.id===item.id&&p.transform.dx===item.x),item);
 e.canvas_after=window.assertBoundedCanvas();check('Bounded canvas after save',e.canvas_after,e.canvas_after);
 const doc=v.bindings.document();
 e.reloadExpectation={groups:structuredClone(doc.groups),objects:structuredClone(doc.objects),assetSources:structuredClone(doc.assetSources),sceneAssets:structuredClone(doc.sceneAssets??[]),inserted:e.inserted};
 return {status:'LOAD_CLOSEUPS_INSERT_SAVE_EXECUTED_PENDING_RELOAD',checks:e.checks,evidence:e};
})()
