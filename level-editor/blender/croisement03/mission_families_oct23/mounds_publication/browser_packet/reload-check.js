(async () => {
 // After a full page reload the editor reopens the saved "(Modified)" Crossings03 map with the imported mission; the State
 // preview must again show the published mound row (3D initial and 3D final) from the pinned bytes.
 const cfg=window.moundsConfig,expected=window.moundsReloadExpectation;if(!cfg||!expected)throw Error('Inject config and saved expectation');
 const checks=[],captures=[],check=(name,value,detail)=>{checks.push({name,pass:!!value,detail});if(!value)throw Error(name+': '+JSON.stringify(detail));};
 const progress=s=>(window.moundsProgress=window.moundsProgress||[]).push({s,t:Date.now()});
 const sleep=ms=>new Promise(r=>setTimeout(r,ms)),WAIT_MS=600000;
 const until=async(test,label)=>{progress('wait:'+label);const end=Date.now()+WAIT_MS;while(Date.now()<end){if(await test())return;await sleep(100);}throw Error('Timeout (600s wait) '+label);};
 const obs=()=>window.observedPublicationResponses??[];
 const fetched=async(path,sha)=>{await until(()=>obs().some(r=>r.path==='/library/'+path),'fetch '+path);await Promise.all(window.observedPublicationPending);const rows=obs().filter(r=>r.path==='/library/'+path);check('Reload fetched pinned bytes '+path,rows.every(r=>r.sha256===sha),rows);};
 const sel=label=>document.querySelector(`select[aria-label="${label}"]`);
 const choose=async(label,value)=>{await until(()=>{const s=sel(label);return s&&[...s.options].some(o=>o.value===value);},'option '+label+'='+value);const s=sel(label);s.value=value;s.dispatchEvent(new Event('change',{bubbles:true}));await until(()=>sel(label)?.value===value,'selected '+label);};
 let v=window.reviewViewport;  // the editor remounts a new viewport when it reopens the saved map
 await until(()=>String((v=window.reviewViewport)?.bindings.document()?.mission?.importedFrom??'').toLowerCase().includes(expected.mission.toLowerCase()),'saved map with mission after reload');
 check('Editor mounted in div#root.app.editor-app after reload',!!document.querySelector('div#root.app.editor-app')&&document.querySelector('#root').contains(v.renderer.domElement));
 await until(()=>{try{window.assertBoundedCanvas();return true;}catch{return false;}},'bounded canvas after reload');check('Bounded canvas after reload',window.assertBoundedCanvas());
 const modeButton=()=>[...document.querySelectorAll('nav[aria-label="Editor mode"] button')].find(b=>b.textContent.trim()==='Mission');
 await until(()=>modeButton()&&!modeButton().disabled,'Mission mode button');modeButton().click();
 const m=cfg.rows.find(x=>x.id===expected.id);check('Reload row known',!!m);
 await choose('State preview asset',m.id);await fetched(m.contract.path,m.contract.sha256);
 for(const view of ['initial','applied']){await choose('State preview view',view);await fetched(m[view].model,m[view].model_sha256);
  await sleep(400);const name='mound-reloaded-'+m.slug+'-'+view;window.scatterStage={name,time:Date.now()};await until(()=>window.scatterCaptures?.[name],name);captures.push(name);}
 return {status:'RELOAD_EXECUTED_PENDING_VISUAL_REVIEW',checks,captures};
})()
