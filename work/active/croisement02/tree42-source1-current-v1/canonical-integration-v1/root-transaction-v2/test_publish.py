from pathlib import Path
import copy,hashlib,importlib.util,json
D=Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location('tree42_publish',D/'publish.py');p=importlib.util.module_from_spec(spec);spec.loader.exec_module(p);p.CORE=D/'shared-core/transaction.py';c=p.core();T=D/'fixture-tests-v4';T.mkdir(exist_ok=False)
def fixture(name):
 q=T/name;q.mkdir();rows=[]
 for i in range(16):
  source=q/f'{i}.source';target=q/f'{i}.target';source.write_bytes(f'new{i}'.encode());target.write_bytes(f'old{i}'.encode());rows.append(dict(source=str(source),target=str(target),old_sha256=p.sha(target),new_sha256=p.sha(source)))
 (q/'unrelated').write_bytes(b'Do not touch');return q,rows
results=[]
for fail in [1,4,13,16,None]:
 q,rows=fixture('failure-'+str(fail));err=None
 try:c.commit(copy.deepcopy(rows),q/'transaction',lambda:None,fail_after=fail)
 except RuntimeError as e:err=str(e)
 assert (err is not None)==(fail is not None)
 assert all(p.sha(r['target'])==r['old_sha256'if fail else 'new_sha256']for r in rows)
 j=json.loads((q/'transaction/journal.json').read_text());assert len(j['files'])==16
 assert all(p.sha(r['backup'])==r['old_sha256']for r in j['files']);assert (q/'unrelated').read_bytes()==b'Do not touch'
 if fail is None:c.restore(j['files'],q/'transaction',j);assert all(p.sha(r['target'])==r['old_sha256']for r in rows)
 results.append(dict(case='failure-'+str(fail),status='PASS',phase=j['phase']))
for kind in ['target','source']:
 q,rows=fixture('stale-'+kind);Path(rows[7][kind]).write_bytes(b'intervening data');before={r['target']:Path(r['target']).read_bytes()for r in rows}
 try:c.commit(copy.deepcopy(rows),q/'transaction',lambda:None);raise AssertionError('Accepted stale '+kind)
 except RuntimeError:pass
 assert all(Path(t).read_bytes()==b for t,b in before.items());results.append(dict(case='stale-'+kind,status='PASS'))
q,rows=fixture('intervening-write');foreign=Path(rows[3]['target'])
def intervening():foreign.write_bytes(b'Intervening writer must survive');raise RuntimeError('postcheck failure')
try:c.commit(copy.deepcopy(rows),q/'transaction',intervening);raise AssertionError('Expected rollback rejection')
except RuntimeError as e:assert 'Rollback refuses external drift' in str(e)
assert foreign.read_bytes()==b'Intervening writer must survive'
j=json.loads((q/'transaction/journal.json').read_text());assert all(p.sha(r['backup'])==r['old_sha256']for r in j['files']);results.append(dict(case='preserve-intervening-write',status='PASS'))
try:p.authority(None,None,{});raise AssertionError('Missing authority accepted')
except RuntimeError as e:assert 'authority' in str(e)
results.append(dict(case='missing-authority-denied',status='PASS'))
plan=p.read(D/'plan.json');proposal=p.read(plan['proposal']['path']);fixture_library=T/'scope-library';fixture_library.mkdir();p.L=fixture_library;
for row in plan['records']:row['target']=str(fixture_library/row['target'].split('/level-editor/library/',1)[1])
proposal_file=T/'proposal.json';proposal_file.write_text(json.dumps(proposal));plan['proposal']={'path':str(proposal_file),'sha256':p.sha(proposal_file)};rows=p.records(plan);assert rows[-1]['target'].endswith('/mission-states/index.json');assert all(r['target'].endswith('.glb')for r in rows[:3]);assert all('/contracts/'in r['target']or r['target'].endswith('/asset.json')for r in rows[4:13]);results.append(dict(case='exact16-resources-first-mission-index-last',status='PASS'))
report=dict(status='PASS',tests=results,canonical_writes=False,core_sha256=p.sha(p.CORE),executor_sha256=p.sha(D/'publish.py'));(T/'report.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps(report))
