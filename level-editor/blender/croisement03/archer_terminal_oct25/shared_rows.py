"""Replace exactly five mission rows and one retained binding manifest, preserving unrelated records."""
from pathlib import Path
import json,hashlib,copy
sha=lambda p:hashlib.sha256(Path(p).read_bytes()).hexdigest()
def style(raw,doc):
 for indent in [1,2]:
  for ascii_ in [False,True]:
   if (json.dumps(doc,indent=indent,ensure_ascii=ascii_)+'\n').encode()==raw:return indent,ascii_
 raise AssertionError('Unrecognized shared serialization; do not normalize implicitly')
def seal(plan,folder,root_override=None):
 folder=Path(folder);folder.mkdir(parents=True,exist_ok=True);out=[]
 for original in plan['records']:
  row=dict(original)
  if row['kind'] not in ['mission_index','retention']:out.append(row);continue
  target=Path(row['target']);read=Path(root_override)/target.relative_to(Path(plan['library']).parents[1]) if root_override else target;raw=read.read_bytes();doc=json.loads(raw);indent,ascii_=style(raw,doc);changes=json.loads(Path(row['rows_source']).read_text());assert sha(row['rows_source'])==row['rows_sha256'];new=copy.deepcopy(doc)
  if row['kind']=='mission_index':
   for change in changes:
    found=[i for i,r in enumerate(new['entries']) if r['id']==change['id']];assert len(found)==1 and new['entries'][found[0]]==change['before'],change['id'];new['entries'][found[0]]=change['after']
   ids=[r['id'] for r in new['entries']];assert len(set(ids))==len(ids)
   own={c['id'] for c in changes};assert [r for r in new['entries'] if r['id'] not in own]==[r for r in doc['entries'] if r['id'] not in own]
  else:
   change=changes['replace_file'];found=[i for i,r in enumerate(new['files']) if r['path']==change['before']['path']];assert len(found)==1 and new['files'][found[0]]==change['before'];new['files'][found[0]]=change['after'];existing={r['path'] for r in new['files']};assert not any(r['path'] in existing for r in changes['add_files']);new['files'].extend(changes['add_files']);assert changes['update_key'] not in new;new[changes['update_key']]=dict(changes['update'],parent_retention_sha256=sha(read));assert all(new[k]==v for k,v in doc.items() if k!='files')
  dest=folder/(row['kind']+'.json');dest.write_bytes((json.dumps(new,indent=indent,ensure_ascii=ascii_)+'\n').encode());row.update(source=str(dest),old_sha256=sha(read),new_sha256=sha(dest));out.append(row)
 return out
