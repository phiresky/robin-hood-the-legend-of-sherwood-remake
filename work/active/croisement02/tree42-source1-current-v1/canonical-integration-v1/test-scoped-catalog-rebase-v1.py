import copy,importlib.util,pathlib,unittest
p=pathlib.Path(__file__).with_name('scoped-catalog-rebase-v1.py');s=importlib.util.spec_from_file_location('scope',p);m=importlib.util.module_from_spec(s);s.loader.exec_module(m)
class Test(unittest.TestCase):
 def setUp(self):
  self.before={'id':'croisement02-tree-42','hash':'old'};self.review={'version':1,'assets':[dict(self.before,hash='new'),{'id':'croisement02-rock','hash':'a'},{'id':'shared-tree','path':'3d-assets/shared/tree/model.glb','hash':'s'},{'id':'leicester-cottage','hash':'l'}]};self.current=copy.deepcopy(self.review);self.current['assets'][0]=self.before;self.scope=m.protected_ids(self.review,[{'assetSources':[{'id':'shared-tree'}]}],[])
 def test_allowed(self):
  self.current['assets'][3]['hash']='later';out,r=m.rebase(self.review,self.current,self.scope,self.before);self.assertEqual(out['assets'][3]['hash'],'later');self.assertEqual(out['assets'][0]['hash'],'new');self.assertEqual(r['unrelated_changed_ids'],['leicester-cottage'])
 def test_protected(self):
  for index in [0,1,2]:
   bad=copy.deepcopy(self.current);bad['assets'][index]['hash']='drift'
   with self.assertRaises(ValueError):m.rebase(self.review,bad,self.scope,self.before)
 def test_headers(self):
  self.current['version']=2
  with self.assertRaises(ValueError):m.rebase(self.review,self.current,self.scope,self.before)
 def test_duplicate(self):
  self.current['assets'].append(self.current['assets'][1])
  with self.assertRaises(ValueError):m.rebase(self.review,self.current,self.scope,self.before)
 def test_order(self):
  self.current['assets'][1:3]=reversed(self.current['assets'][1:3])
  with self.assertRaises(ValueError):m.rebase(self.review,self.current,self.scope,self.before)
 def test_added_scoped(self):
  self.current['assets'].append({'id':'croisement02-new'})
  with self.assertRaises(ValueError):m.rebase(self.review,self.current,self.scope,self.before)
 def test_dependency_scope(self):self.assertIn('shared-tree',m.protected_ids(self.review,[],['3d-assets/shared/tree/model.glb']))
 def test_unrelated_add_remove(self):
  self.current['assets'][-1]={'id':'york-new','hash':'y'};out,_=m.rebase(self.review,self.current,self.scope,self.before);self.assertEqual(out['assets'][-1],self.current['assets'][-1])
if __name__=='__main__':unittest.main()
