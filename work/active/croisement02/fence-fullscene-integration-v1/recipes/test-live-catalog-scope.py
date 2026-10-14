from pathlib import Path
import tempfile,shutil,json,hashlib,subprocess,copy
h=lambda x:hashlib.sha256(json.dumps(x,sort_keys=True,separators=(',',':')).encode()).hexdigest()
with tempfile.TemporaryDirectory() as tmp:
 d=Path(tmp);shutil.copyfile(Path(__file__).with_name('live-catalog-scope.py'),d/'live-catalog-scope.py');base={'version':1,'assets':[{'id':'croisement02-fence','model':'a'},{'id':'york-house','model':'old'}]};policy={'canonical_path':str(d/'index.json'),'candidate_snapshot_sha256':'test','headers_sha256':h({'version':1}),'protected_rows':{'croisement02-fence':h(base['assets'][0])},'protected_order':['croisement02-fence']};(d/'catalog-scope-policy.json').write_text(json.dumps(policy))
 def run(value,good):
  (d/'index.json').write_text(json.dumps(value));r=subprocess.run(['python3',str(d/'live-catalog-scope.py')],capture_output=True,text=True);assert (r.returncode==0)==good,r.stderr
 run(base,True)
 v=copy.deepcopy(base);v['assets'][1]['model']='new';run(v,True)
 v=copy.deepcopy(base);v['assets'][0]['model']='bad';run(v,False)
 v=copy.deepcopy(base);v['assets'].append({'id':'croisement02-new'});run(v,False)
 v=copy.deepcopy(base);v['version']=2;run(v,False)
 v=copy.deepcopy(base);v['assets'].pop(0);run(v,False)
 v=copy.deepcopy(base);v['assets'].append(v['assets'][0]);run(v,False)
print('PASS seven live-scope cases')
