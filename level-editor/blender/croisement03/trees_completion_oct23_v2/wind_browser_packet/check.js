(async () => {
 // Load proof of the 7 installed native canopy bindings in the normal editor: stored pins, descriptors,
 // group-mode part ids, live scenery effects with loaded frames and no clock error (frame bytes are pinned
 // by the server-side scene-asset reader at install), and native-camera captures. No insertion, save, reload or mission-phase claim.
 const v=window.reviewViewport,T=window.reviewThree,cfg=window.c03WindConfig;
 const e=window.c03WindEvidence={checks:[],captures:[],effects:{},http:[]};
 const check=(name,value,detail)=>{e.checks.push({name,pass:!!value,detail});if(!value)throw Error(name+': '+JSON.stringify(detail));};
 const sleep=ms=>new Promise(r=>setTimeout(r,ms));
 const until=async(test,label)=>{const end=Date.now()+600000;while(Date.now()<end){if(await test())return;await sleep(100);}throw Error('Timeout (600s wait) '+label);};
 const capture=async name=>{window.scatterStage={name,time:Date.now()};await until(()=>window.scatterCaptures?.[name],name);e.captures.push(name);};
 check('Actual editor fixture available',v&&T&&cfg);
 e.canvas=window.assertBoundedCanvas();check('Bounded production-layout canvas',e.canvas,e.canvas);
 const doc=structuredClone(v.bindings.document());
 check('Exact map group and part counts',doc.groups.length===cfg.expected_counts.groups&&doc.objects.length===cfg.expected_counts.objects,{groups:doc.groups.length,objects:doc.objects.length,expected:cfg.expected_counts});
 const FIELDS=['id','model','model_sha256','descriptor','descriptor_sha256'];const stored=r=>Object.fromEntries(FIELDS.map(k=>[k,r?.[k]]));
 for(const[id,pin]of Object.entries(cfg.assets)){
  const refs=(doc.assetSources??[]).filter(r=>r.id===id);check('One map source ref '+id,refs.length===1,refs.length);
  check('Installed stored pins '+id,JSON.stringify(stored(refs[0]))===JSON.stringify({id,model:pin.model,model_sha256:pin.model_sha256,descriptor:pin.descriptor,descriptor_sha256:pin.descriptor_sha256}),stored(refs[0]));
  const group=doc.groups.find(g=>g.id===id);check('Placement '+id,group&&JSON.stringify(group.transform)===JSON.stringify(pin.transform),group?.transform);
  const parts=doc.objects.filter(o=>o.group===id);check('Group-mode part id '+id,parts.length===1&&parts[0].id===id+':scenery-animation'&&parts[0].node===`asset:${id}:scenery-animation`,parts.map(p=>[p.id,p.node]));
 }
 const precedent=doc.objects.filter(o=>o.node==='asset:croisement03-native-arbre06:scenery-animation');check('Installed Arbre06 part unchanged',precedent.length===1&&precedent[0].id==='scenery-animation',precedent.map(p=>p.id));
 await until(()=>{const d=v.scenery?.descriptors;return d&&Object.keys(cfg.assets).every(id=>d.get(id));},'descriptors loaded');
 const effects=()=>[...v.scenery.effects.entries()];
 await until(()=>Object.keys(cfg.assets).every(id=>effects().some(([k,x])=>k===`${id}:scenery-animation/${cfg.assets[id].animation_id}`&&x.frames)),'effect frames loaded');
 for(const[id,pin]of Object.entries(cfg.assets)){
  const key=`${id}:scenery-animation/${pin.animation_id}`;const fx=v.scenery.effects.get(key);
  e.effects[id]={key,descriptorSha256:fx?.descriptorSha256,frames:fx?.frames?.length??fx?.frames?.frames?.length??null,clockError:fx?.clockError??null,visible:fx?.mesh?.visible};
  check('Live effect '+id,fx&&fx.descriptorSha256===pin.descriptor_sha256&&fx.frames&&!fx.clockError,e.effects[id]);
  const d=v.scenery.descriptors.get(id);check('Descriptor animation '+id,d.gameplay.animations.length===1&&d.gameplay.animations[0].profile===pin.profile&&JSON.stringify(d.gameplay.animations[0].anchor)===JSON.stringify(pin.anchor),d.gameplay.animations[0]);
 }
 check('Precedent Arbre06 effect still live',effects().some(([k,x])=>k==='scenery-animation/native-arbre06'&&x.frames&&!x.clockError),effects().map(([k])=>k));
 const el=doc.camera.elevation_deg*Math.PI/180;v.select(null);v.setPerspective(0);
 for(const[id,pin]of Object.entries(cfg.assets)){
  const fx=v.scenery.effects.get(`${id}:scenery-animation/${pin.animation_id}`);fx.mesh.updateWorldMatrix(true,true);
  const box=new T.Box3().setFromObject(fx.mesh),center=box.getCenter(new T.Vector3()),size=box.getSize(new T.Vector3());
  v.applyState(v.lookState(center.clone().addScaledVector(new T.Vector3(0,Math.sin(el),Math.cos(el)),Math.max(800,size.length()*2)),center,Math.max(260,size.x,size.y,size.z)*1.2));
  await sleep(500);await capture('c03-wind-'+id.replace('croisement03-native-',''));
 }
 await Promise.all(window.observedPublicationPending??[]);
 const obs=window.observedPublicationResponses??[];
 const catalogs=obs.filter(r=>r.path==='/library/3d-assets/index.json');check('Installed catalog bytes',catalogs.length>0&&catalogs.every(r=>r.sha256===cfg.catalog_sha256),catalogs);
 const maps=obs.filter(r=>r.path==='/library/scenes/croisement03.rhlos-map.json');check('Installed map bytes',maps.length>0&&maps.every(r=>r.sha256===cfg.map_sha256),maps);
 const after=v.bindings.document();check('Document unchanged by review',JSON.stringify(after.groups)===JSON.stringify(doc.groups)&&JSON.stringify(after.objects)===JSON.stringify(doc.objects),null);
 e.canvas_after=window.assertBoundedCanvas();check('Bounded canvas after captures',e.canvas_after,e.canvas_after);
 return {status:'LOAD_PIN_SELECTION_CAPTURES_EXECUTED_PENDING_VISUAL_REVIEW',checks:e.checks,evidence:e};
})()
