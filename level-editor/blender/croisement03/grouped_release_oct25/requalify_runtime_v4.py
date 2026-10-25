"""Fresh browser packet after independently checked production motion requalification."""
from pathlib import Path
import json, hashlib, shutil, subprocess
WT=Path(__file__).resolve().parents[4]
B=WT/'level-editor/work/active/croisement03/recovery-oct12-v1'
old=B/'bank-archer-mounds-browser-oct25-v3'; new=B/'bank-archer-mounds-browser-oct25-v4'
sha=lambda p: hashlib.sha256(Path(p).read_bytes()).hexdigest()
load=lambda p: json.loads(Path(p).read_text())
def dump(p,v): p.write_text(json.dumps(v,indent=2)+'\n')
receipt=old/'runtime-requalification-root.json'
assert sha(receipt)=='dfefdc071131f6109a2804b7071e0af2baeeb825a675111f8988ab87cc15185b'
r=load(receipt); m=load(old/'manifest.json'); expected=load(old/'expected-own-rows.json'); config=load(old/'archer/config.json')
assert not m['runtime_sealed'] and not (old/'browser-result').exists()
contracts=[str(Path(m['library'])/row['contract']['path']) for row in config['rows']]
assert set(contracts)==set(r['result']) and len(contracts)==5
for contract,row in zip(contracts,config['rows']):
 assert r['result'][contract]==row['motion_expect'], row['id']
 assert len(row['motion_expect'])==7
assert r['runtime_path']==expected['motion_runtime']['path']
# The root receipt supplies production observations. The seal reruns this oracle
# and verifies the new runtime hash immediately before admission.
shutil.copytree(old,new,ignore=shutil.ignore_patterns('__pycache__'))
old_runtime=expected['motion_runtime']['sha256']; expected['motion_runtime']['sha256']=r['runtime_sha256']
dump(new/'expected-own-rows.json',expected)
dump(new/'runtime-requalification-check.json',{'status':'ALL_FIVE_CONTRACTS_EXACT_EXPECTATIONS_UNCHANGED','receipt_sha256':sha(receipt),'old_runtime_sha256':old_runtime,'new_runtime_sha256':r['runtime_sha256'],'contracts':contracts,'clock_samples':35,'expected_values_changed':False,'seal_rechecks_production_oracle':True})
m.update(runtime_sealed=False,status='PREPARED_UNSEALED_NOT_LAUNCHED',supersedes={'packet':str(old),'manifest_sha256':sha(old/'manifest.json'),'reason':'Exact five-contract production motion requalification after shared runtime update'})
m['pins']={str(f):sha(f) for f in new.rglob('*') if f.is_file() and f.name!='manifest.json' and '__pycache__' not in f.parts}
m['pins'].update({str(f):sha(f) for f in Path(__file__).parent.glob('*.py')});dump(new/'manifest.json',m)
for phase in ['bank','archer','mounds']:
 for name in ['check.js','reload-check.js']:
  assert sha(old/phase/name)==sha(new/phase/name)
  subprocess.run(['node','--check',str(new/phase/name)],check=True)
assert sha(old/'seal-runtime.py')==sha(new/'seal-runtime.py')
assert sha(old/'shared_rows.py')==sha(new/'shared_rows.py')
for path,h in m['pins'].items():assert sha(path)==h
print(json.dumps({'packet':str(new),'manifest_sha256':sha(new/'manifest.json'),'pins':len(m['pins']),'contracts':5,'clock_samples':35,'no_browser_launched':True}))
