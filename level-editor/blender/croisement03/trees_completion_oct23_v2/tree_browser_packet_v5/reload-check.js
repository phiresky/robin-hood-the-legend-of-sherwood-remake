(async () => {
 // After Page.reload: the normal editor reopens the saved croisement03 map; groups/objects/refs must equal the
 // pre-reload document exactly, the 8 trees load the installed bytes again, and each gets a native close-up.
 const expected=window.c03TreesReloadExpectation,cfg=window.c03TreesConfig;if(!expected||!cfg)throw Error('Inject expectation/config');
 const checks=[],check=(name,value,detail)=>{checks.push({name,pass:!!value,detail});if(!value)throw Error(name+': '+JSON.stringify(detail));};
 const sleep=ms=>new Promise(r=>setTimeout(r,ms)),until=async(test,label)=>{const end=Date.now()+600000;while(Date.now()<end){if(await test())return;await sleep(100);}throw Error('Timeout (600s wait) '+label);};
 const captures=[],capture=async name=>{window.scatterStage={name,time:Date.now()};await until(()=>window.scatterCaptures?.[name],name);captures.push(name);};
 const stable=x=>Array.isArray(x)?x.map(stable):x&&typeof x==='object'?Object.fromEntries(Object.keys(x).sort().map(k=>[k,stable(x[k])])):x,same=(a,b)=>JSON.stringify(stable(a))===JSON.stringify(stable(b));
 try{await until(()=>window.reviewViewport?.bindings.document()?.groups.some(g=>g.id===expected.inserted.at(-1).id),'saved-map reload');}
catch(err){const d=window.reviewViewport?.bindings.document();throw Error(err.message+' '+JSON.stringify({viewport:!!window.reviewViewport,map:d?.map,groups:d?.groups?.length,expectedInserted:expected.inserted.map(i=>i.id),lastGroups:d?.groups?.slice(-4).map(g=>({id:g.id,name:g.name,asset:g.asset})),matchingAsset:d?.groups?.filter(g=>expected.inserted.some(i=>i.asset&&g.asset===i.asset)).map(g=>g.id),title:document.querySelector('header,h1')?.textContent?.slice(0,120),result:document.querySelector('#result')?.textContent?.slice(0,80)}));}
 const v=window.reviewViewport,T=window.reviewThree,doc=structuredClone(v.bindings.document());
 check('Reopened the saved (Modified) document',sessionStorage.getItem('c03-trees-reopen')==='true'&&/\(Modified\)/.test(document.querySelector('header,h1')?.textContent??''),document.querySelector('header,h1')?.textContent?.slice(0,80));
 for(const field of ['groups','objects','assetSources','sceneAssets'])check('Reload exact '+field,same(doc[field]??[],expected[field]??[]));
 check('Bounded canvas after reload',window.assertBoundedCanvas());
 await until(()=>{const d=v.scenery?.descriptors;return d&&Object.keys(cfg.assets).every(id=>d.get(id));},'reload descriptors');
 const el=doc.camera.elevation_deg*Math.PI/180;v.select(null);v.setPerspective(0);
 for(const id of Object.keys(cfg.assets)){const wrapper=v.groupViews.get(id)?.wrapper;check('Reload group view '+id,!!wrapper);
  await until(()=>{wrapper.updateWorldMatrix(true,true);return !new T.Box3().setFromObject(wrapper).isEmpty();},'reload geometry '+id);
  let triangles=0;wrapper.traverse(o=>{if(o.isMesh)triangles+=(o.geometry.index?.count??o.geometry.attributes.position.count)/3;});check('Reload triangles '+id,triangles===cfg.assets[id].triangles,triangles);
  const box=new T.Box3().setFromObject(wrapper),center=box.getCenter(new T.Vector3()),size=box.getSize(new T.Vector3());
  v.applyState(v.lookState(center.clone().addScaledVector(new T.Vector3(0,Math.sin(el),Math.cos(el)),Math.max(400,size.length()*2)),center,Math.max(size.x,size.y,size.z)*.75));await sleep(400);await capture('c03-reload-'+id.replace('croisement03-',''));}
 await Promise.all(window.observedPublicationPending??[]);
 for(const[id,pin]of Object.entries(cfg.assets)){const rows=(window.observedPublicationResponses??[]).filter(r=>r.path==='/library/'+pin.model);check('Reload fetched installed model '+id,rows.length>0&&rows.every(r=>r.sha256===pin.model_sha256),rows);}
 return {status:'RELOAD_EXECUTED_PENDING_VISUAL_REVIEW',checks,captures};
})()
