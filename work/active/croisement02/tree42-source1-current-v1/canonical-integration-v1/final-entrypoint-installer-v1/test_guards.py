import importlib.util,json,tempfile,unittest
from pathlib import Path
D=Path(__file__).resolve().parent
def load(name,file):
 s=importlib.util.spec_from_file_location(name,D/file);m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m
m=load('installer','install.py');c=load('core','transaction.py')
class Guards(unittest.TestCase):
 def events(self):return [{'event':e,'detail':{'exit_code':0}} for e in ['admitted','child-started','attempt-terminal','released','terminal']]
 def test_terminal_ok(self):m.terminal(self.events(),{'server_closed':True,'browser_exit':0})
 def test_nonexecution_rejected(self):
  with self.assertRaises(RuntimeError):m.terminal([{'event':'admitted'},{'event':'released'},{'event':'terminal','detail':{'exit_code':0}}])
 def test_failure_rejected(self):
  x=self.events();x[2]['detail']['exit_code']=1
  with self.assertRaises(RuntimeError):m.terminal(x)
 def test_signal_rejected(self):
  x=self.events();x.insert(2,{'event':'signal'})
  with self.assertRaises(RuntimeError):m.terminal(x)
 def test_unclosed_rejected(self):
  with self.assertRaises(RuntimeError):m.terminal(self.events(),{'server_closed':False,'browser_exit':0})
 def fixture(self,t):
  p=Path(t);rows=[]
  for i in range(3):
   a=p/f'target{i}';b=p/f'source{i}';a.write_text('old'+str(i));b.write_text('new'+str(i));rows.append({'target':str(a),'source':str(b),'old_sha256':m.sha(a),'new_sha256':m.sha(b)})
  return p,rows
 def test_commit_only_declared_three_with_backups(self):
  with tempfile.TemporaryDirectory() as t:
   p,rows=self.fixture(t);sentinel=p/'retention.json';sentinel.write_text('unchanged');c.commit(rows,p/'journal',lambda:None);self.assertEqual(sentinel.read_text(),'unchanged');self.assertEqual(len(list((p/'journal').glob('*.backup'))),3)
   for row in rows:self.assertEqual(m.sha(row['target']),row['new_sha256'])
 def test_mid_commit_rolls_back(self):
  with tempfile.TemporaryDirectory() as t:
   p,rows=self.fixture(t)
   with self.assertRaises(RuntimeError):c.commit(rows,p/'journal',lambda:None,fail_after=1)
   for row in rows:self.assertEqual(m.sha(row['target']),row['old_sha256'])
 def test_precommit_drift_refuses_replacement(self):
  with tempfile.TemporaryDirectory() as t:
   p,rows=self.fixture(t)
   with self.assertRaises(RuntimeError):c.commit(rows,p/'journal',lambda:None,precommit=lambda:Path(rows[1]['target']).write_text('external'))
   self.assertEqual(Path(rows[1]['target']).read_text(),'external');self.assertEqual(m.sha(rows[0]['target']),rows[0]['old_sha256'])
if __name__=='__main__':unittest.main()
