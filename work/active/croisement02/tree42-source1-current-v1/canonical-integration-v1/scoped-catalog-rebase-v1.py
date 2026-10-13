"""Validate a catalog rebase without invalidating unchanged scoped browser evidence."""
import copy, hashlib, json

def digest(value):
 return hashlib.sha256(json.dumps(value,sort_keys=True,separators=(',',':')).encode()).hexdigest()
def strings(value):
 if isinstance(value,str):yield value.removeprefix('/library/')
 elif isinstance(value,dict):
  for child in value.values():yield from strings(child)
 elif isinstance(value,list):
  for child in value:yield from strings(child)
def rows(catalog):
 result={}
 for row in catalog['assets']:
  key=row['id']
  if key in result:raise ValueError('Duplicate catalog id '+key)
  result[key]=row
 return result
def protected_ids(reviewed, documents, dependency_keys):
 references=set(dependency_keys)
 for doc in documents:references.update(strings(doc))
 protected=set()
 for key,row in rows(reviewed).items():
  row_strings=set(strings(row))
  if key.startswith('croisement02-') or any('/croisement02/' in s for s in row_strings) or key in references or any(s in references for s in row_strings if s.startswith('3d-assets/')):
   protected.add(key)
 if 'croisement02-tree-42' not in protected:raise ValueError('Tree42 scope missing')
 return protected

def rebase(reviewed,current,protected,expected_tree42):
 old=rows(reviewed);live=rows(current);key='croisement02-tree-42'
 if {k:v for k,v in reviewed.items() if k!='assets'}!={k:v for k,v in current.items() if k!='assets'}:raise ValueError('Catalog headers changed')
 if key not in protected or not protected.issubset(old):raise ValueError('Invalid protected scope')
 for asset,row in live.items():
  if (asset.startswith('croisement02-') or any('/croisement02/' in value for value in strings(row))) and asset not in protected:raise ValueError('New scoped asset '+asset)
 for asset in protected:
  expected=expected_tree42 if asset==key else old[asset]
  if live.get(asset)!=expected:raise ValueError('Protected asset changed '+asset)
 if [r['id'] for r in reviewed['assets'] if r['id'] in protected]!=[r['id'] for r in current['assets'] if r['id'] in protected]:raise ValueError('Protected asset ordering changed')
 result=copy.deepcopy(current)
 result['assets']=[copy.deepcopy(old[key]) if r['id']==key else r for r in result['assets']]
 output=rows(result)
 assert all(output[k]==old[k] for k in protected)
 assert all(output[k]==v for k,v in live.items() if k!=key)
 changes=sorted(k for k in old.keys()|live.keys() if k not in protected and old.get(k)!=live.get(k))
 return result,{'status':'PASS_SCOPED_CATALOG_EQUIVALENCE_AND_UNRELATED_CURRENT_ROWS_PRESERVED','protected_ids':sorted(protected),'protected_rows_sha256':digest({k:old[k] for k in sorted(protected)}),'headers_sha256':digest({k:v for k,v in reviewed.items() if k!='assets'}),'unrelated_changed_ids':changes,'all_current_unrelated_rows_preserved':True,'protected_order_preserved':True}
