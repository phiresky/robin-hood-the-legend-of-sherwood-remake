(async () => {
 // Load-only normal-editor proof of the installed static Croisement03 Tree25: no palette insertion,
 // no save, no reload, no wind claim. Every wait is bounded by the 900 s stage budget.
 const v=window.reviewViewport,T=window.reviewThree,cfg=window.c03Tree25Config;
 const e=window.c03Tree25Evidence={checks:[],selection:[],captures:[],http:[],descriptors:{},triangles:{}};
 const check=(name,value,detail)=>{e.checks.push({name,pass:!!value,detail});if(!value)throw Error(name+': '+JSON.stringify(detail));};
 const sleep=ms=>new Promise(r=>setTimeout(r,ms));
 const WAIT_MS=600000;const until=async(test,label)=>{const end=Date.now()+WAIT_MS;while(Date.now()<end){if(await test())return;await sleep(100);}throw Error('Timeout (600s wait) '+label);};
 const capture=async name=>{window.scatterStage={name,time:Date.now()};await until(()=>window.scatterCaptures?.[name],name);e.captures.push(name);};
 check('Actual editor fixture available',v&&T&&cfg);
 e.canvas=window.assertBoundedCanvas();check('Bounded production-layout canvas',e.canvas,e.canvas);
 const initial=structuredClone(v.bindings.document());
 check('Exact map group and part counts',initial.groups.length===cfg.expected_counts.groups&&initial.objects.length===cfg.expected_counts.objects,{groups:initial.groups.length,objects:initial.objects.length,expected:cfg.expected_counts});
 const FIELDS=['id','model','model_sha256','descriptor','descriptor_sha256'];
 const stored=ref=>Object.fromEntries(FIELDS.map(k=>[k,ref?.[k]]));
 const refs=[...(initial.assetSources??[])];
 for(const[id,pin]of Object.entries(cfg.assets)){
  const found=refs.filter(r=>r.id===id);
  check('One map source ref '+id,found.length===1,found.map(stored));
  check('Installed stored pins '+id,JSON.stringify(stored(found[0]))===JSON.stringify({id,model:pin.model,model_sha256:pin.model_sha256,descriptor:pin.descriptor,descriptor_sha256:pin.descriptor_sha256}),stored(found[0]));
 }
 await until(()=>{const d=v.scenery?.descriptors;return d&&Object.keys(cfg.assets).every(id=>d.get(id));},'v.scenery.descriptors loaded');
 for(const[id,pin]of Object.entries(cfg.assets)){
  const d=v.scenery.descriptors.get(id);
  e.descriptors[id]={parts:d.parts.map(p=>p.node),collision:d.gameplay?.collision,sightOrder:d.gameplay?.sightOrder,
   movementClearances:(d.gameplay?.movementClearances??[]).length};
  check('Descriptor parts and gameplay match installed '+id,JSON.stringify(e.descriptors[id].parts)===JSON.stringify(pin.parts)&&d.gameplay?.collision===pin.collision&&JSON.stringify(d.gameplay?.sightOrder)===JSON.stringify(pin.sight_order)&&e.descriptors[id].movementClearances===pin.movement_clearances,e.descriptors[id]);
  const group=initial.groups.find(g=>g.id===pin.group);check('Map group exists '+id,!!group,pin.group);
  check('Retained placement '+id,JSON.stringify(group.transform)===JSON.stringify(pin.placement),group.transform);
  const parts=initial.objects.filter(p=>p.group===group.id);
  check('Exact part membership '+id,JSON.stringify(parts.map(p=>p.node).sort())===JSON.stringify(pin.parts.map(n=>`asset:${id}:${n}`).sort()),parts.map(p=>p.node));
  const wrapper=v.groupViews.get(group.id)?.wrapper;check('Group view '+id,!!wrapper);
  await until(()=>{wrapper.updateWorldMatrix(true,true);return !new T.Box3().setFromObject(wrapper).isEmpty();},'group geometry '+id);
  let triangles=0,meshes=0;wrapper.traverse(o=>{if(o.isMesh){meshes++;triangles+=(o.geometry.index?.count??o.geometry.attributes.position.count)/3;}});
  e.triangles[id]={triangles,meshes};
  check('Exact installed triangle count '+id,triangles===pin.triangles&&meshes>0,e.triangles[id]);
  const titled=()=>[...document.querySelectorAll('.object-list li.depth-0')].filter(r=>r.title===(group.name??group.id));
  check('Group UI rows '+id,titled().length>0,titled().length);
  let rowIndex=-1;
  for(const[i,candidate]of titled().entries()){candidate.scrollIntoView({block:'center'});candidate.click();await sleep(200);if(v.bindings.selection()?.kind==='group'&&v.bindings.selection()?.id===group.id){rowIndex=i;break;}}
  check('Group selected by actual id '+id,rowIndex>=0,{tried:titled().length});
  const groupRow=()=>titled()[rowIndex];
  groupRow().querySelector('.chev-btn').click();
  const children=()=>{const result=[];for(let r=groupRow().nextElementSibling;r?.classList.contains('depth-1');r=r.nextElementSibling)result.push(r);return result;};
  await until(()=>children().length===parts.length,'expanded parts '+id);
  for(const part of parts){const r=children().find(r=>r.title===(part.name??part.id));check('Part UI row '+part.id,!!r);r.click();await until(()=>v.bindings.selection()?.id===part.id,'part selection '+part.id);e.selection.push({group:group.id,part:part.id,node:part.node});}
  groupRow().querySelector('.chev-btn').click();
  const box=new T.Box3().setFromObject(wrapper),center=box.getCenter(new T.Vector3()),size=box.getSize(new T.Vector3()),el=initial.camera.elevation_deg*Math.PI/180;
  v.select(null);v.setPerspective(0);
  for(const[label,turn]of[['native',0],['orbit90',Math.PI/2],['orbit180',Math.PI]]){
   const dir=new T.Vector3(Math.sin(turn)*Math.cos(el),Math.sin(el),Math.cos(turn)*Math.cos(el));
   v.applyState(v.lookState(center.clone().addScaledVector(dir,Math.max(400,size.length()*2)),center,Math.max(size.x,size.y,size.z)*.9));
   await sleep(300);await capture('c03-tree25-'+label);
  }
 }
 await Promise.all(window.observedPublicationPending??[]);
 const obs=window.observedPublicationResponses??[];
 for(const[id,pin]of Object.entries(cfg.assets)){
  const want={['/library/'+pin.model]:pin.model_sha256,['/library/'+pin.descriptor]:pin.descriptor_sha256};
  const rows=obs.filter(r=>r.path.startsWith('/library/3d-assets/croisement03/'+id+'/'));
  check('Fetched asset bytes are the installed pins '+id,rows.length>0&&rows.every(r=>want[r.path]!==undefined&&want[r.path]===r.sha256)&&rows.some(r=>r.path==='/library/'+pin.model),rows);
  e.http.push(...rows);
 }
 const catalogs=obs.filter(r=>r.path==='/library/3d-assets/index.json');check('Actual installed catalog bytes',catalogs.length>0&&catalogs.every(r=>r.sha256===cfg.catalog_sha256),catalogs);
 const maps=obs.filter(r=>r.path==='/library/scenes/croisement03.rhlos-map.json');check('Actual installed map bytes',maps.length>0&&maps.every(r=>r.sha256===cfg.map_sha256),maps);
 const after=v.bindings.document();
 check('Document unchanged by review',JSON.stringify(after.groups)===JSON.stringify(initial.groups)&&JSON.stringify(after.objects)===JSON.stringify(initial.objects),null);
 e.canvas_after=window.assertBoundedCanvas();check('Bounded canvas after captures',e.canvas_after,e.canvas_after);
 return {status:'LOAD_PIN_SELECTION_CAPTURES_EXECUTED_PENDING_VISUAL_REVIEW',checks:e.checks,evidence:e};
})()
