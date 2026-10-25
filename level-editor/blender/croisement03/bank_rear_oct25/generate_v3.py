"""One root-authorized call; preserve exact frozen input and all three references."""
import json,hashlib,shutil,os,subprocess,time,tempfile
from pathlib import Path
WT=Path(__file__).resolve().parents[4];O=WT/'level-editor/work/active/croisement03/recovery-oct12-v1/bank052-rear-correction-oct25-v3';P=O/'input';E=O/'experiment';sha=lambda p:hashlib.sha256(Path(p).read_bytes()).hexdigest()
R=O/'root-input-decision-oct25.json';r=json.loads(R.read_text());assert r['status']=='ROOT_APPROVED_ONE_SCOPED_TEXTURE_GENERATION';assert sha(P/'freeze.json')==r['freeze_sha256'];pins=json.loads((P/'freeze.json').read_text());assert all(sha(P/k)==v for k,v in pins.items());assert not E.exists() and not (O/'generation-started.json').exists()
E.mkdir()
for k in pins:shutil.copyfile(P/k,E/k)
refs=json.loads((E/'reference-crops.json').read_text());assert len(refs)==3
(E/'auxiliary-references.json').write_text(json.dumps({'input_sha256':sha(E/'input.png'),'lighting_sha256':sha(E/'solid.png'),'references':refs},indent=2)+'\n')
g=json.loads((O/'receiver-report.json').read_text());ap={'status':'approved','approved_by':'user','decided_by':'root under existing user authorization','geometry_revision':g['geometry']['geometry_sha256'],'input_sha256':sha(E/'input.png'),'mask_sha256':sha(E/'mask.png'),'lighting_sha256':sha(E/'solid.png'),'views_json_sha256':sha(E/'views.json'),'source_decision':{'receipt':str(R),'sha256':sha(R),'freeze_sha256':r['freeze_sha256']},'scope':r['scope'],'texture_approval':'pending'};(E/'approval.json').write_text(json.dumps(ap,indent=2)+'\n')
driver=WT/'level-editor/pipeline/src/refinement/generate-textures.ts';source=driver.read_text();adapt=source.replace('8 views','20 views').replace('eight views','twenty views');assert adapt!=source
(O/'generation-driver.ts').write_text(adapt)
with tempfile.NamedTemporaryFile(mode='w',suffix='.ts',prefix='.bank052-rear-',dir=driver.parent,delete=False) as f:f.write(adapt);tmp=Path(f.name)
argv=['node',str(tmp),str(E),'--generate','--provider','openrouter','--prompt-variant','short','--no-mask','--lighting-reference',str(E/'solid.png'),'--auxiliary-references',str(E/'auxiliary-references.json'),'--prompt-suffix',(E/'prompt.txt').read_text().strip()]
start={'status':'ONE_AUTHORIZED_CALL_STARTED_NO_AUTOMATIC_RETRY','time':time.time(),'receipt_sha256':sha(R),'driver_source_sha256':sha(driver),'adapter_sha256':sha(tmp),'argv':argv,'references':3};(O/'generation-started.json').write_text(json.dumps(start,indent=2)+'\n')
try:
 with (O/'generation-stdout.log').open('w') as out,(O/'generation-stderr.log').open('w') as err:
  proc=subprocess.run(argv,cwd=WT,env=dict(os.environ,NODE_USE_ENV_PROXY='1'),stdout=out,stderr=err,timeout=1800)
 (O/'generation-run.json').write_text(json.dumps(dict(start,status='CALL_FINISHED',returncode=proc.returncode,seconds=time.time()-start['time']),indent=2)+'\n');print(json.dumps({'returncode':proc.returncode,'seconds':round(time.time()-start['time'],1)}))
finally:tmp.unlink(missing_ok=True)
