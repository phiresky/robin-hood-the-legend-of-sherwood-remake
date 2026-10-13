"""Trace tiny canopy-contact witnesses back to unchanged original surface/UV IDs."""
from pathlib import Path
import ast,sys,json,io
import numpy as np
from PIL import Image
from build_retained_receiver_leaf_proof import load,arr,sha
from audit_retained_receiver_leaf_proof import image_bytes
from qualify import matrix
ROOT=Path(__file__).resolve().parents[4];B=ROOT/'level-editor/work/active/croisement02/profile01-current-input-v1';OUT=B/'contact-surface-identity-v1';OUT.mkdir(exist_ok=False);r=np.deg2rad(35);cache={};hits={}
recipe=Path(__file__).with_name('audit_sprig_full_scene_first_hit.py');tree=ast.parse(recipe.read_text());function=next(n for n in tree.body if isinstance(n,ast.FunctionDef)and n.name=='trace');text=ast.unparse(function).replace("for p in d['meshes'][node['mesh']]['primitives']:","for primitive_index,p in enumerate(d['meshes'][node['mesh']]['primitives']):").replace('rgb[pi] = rgba[j]',"rgb[pi] = rgba[j]; hits[pi] = dict(node=ni, primitive=primitive_index, triangle=int(use[j]), material=mat.get('name'), rgba=rgba[j].tolist(), depth=float(dist[j]), barycentric=bary[j].tolist(), texture_pixel=xy[j].tolist())");exec(compile(text,str(recipe),'exec'));sys.argv.append('--respect-sidedness')
model=B/'source-role-components-v1/tree00-source-components.glb';d,b=load(model);report=json.loads((B/'all14-initial-tree-role-cpu-v1/report.json').read_text());rows=[];surface_ids=set()
for row in report['rows']:
 frame=row['frame'];points=np.array(sorted(set(tuple(p)for key in ['crown_extra_native_visible_positions','native_crown_rgba_difference_positions']for p in row[key])));hits.clear();trace(d,b,[0],frame,points);records=[]
 for i,h in hits.items():
  node=d['nodes'][h['node']];p=d['meshes'][node['mesh']]['primitives'][h['primitive']];ids=arr(d,b,p['indices']).reshape(-1,3)[h['triangle']];v=arr(d,b,p['attributes']['POSITION'])[ids];world=(np.c_[v,np.ones(3)]@matrix(node).T)[:,:3];q=np.c_[world[:,0],world[:,2]*np.sin(r)-world[:,1]*np.cos(r),world[:,1]*np.sin(r)+world[:,2]*np.cos(r)];base=np.array(h['barycentric'])@q;h.update(current_art_pixel=points[i].tolist(),original_surface_point_art_depth=base.tolist(),original_triangle_art_depth=q.tolist());surface_ids.add((h['node'],h['primitive'],h['triangle']));records.append(h)
 rows.append(dict(frame=frame,witnesses=records))
triangles=[]
for ni,pi,ti in sorted(surface_ids):
 n=d['nodes'][ni];p=d['meshes'][n['mesh']]['primitives'][pi];ids=arr(d,b,p['indices']).reshape(-1,3)[ti];v=arr(d,b,p['attributes']['POSITION'])[ids];world=(np.c_[v,np.ones(3)]@matrix(n).T)[:,:3];q=np.c_[world[:,0],world[:,2]*np.sin(r)-world[:,1]*np.cos(r),world[:,1]*np.sin(r)+world[:,2]*np.cos(r)];triangles.append(dict(node=ni,primitive=pi,triangle=ti,art_depth_vertices=q.tolist(),uv=arr(d,b,p['attributes']['TEXCOORD_0'])[ids].tolist()))
(OUT/'report.json').write_text(json.dumps(dict(status='ORIGINAL_SURFACE_PROVENANCE_NO_REPAIR',model_sha256=sha(model),witness_report_sha256=sha(B/'all14-initial-tree-role-cpu-v1/report.json'),unique_original_triangles=len(triangles),triangles=triangles,rows=rows,limits=['Actual original surface/UV identities; not a pixel-prism construction recipe.','Attribution domain remains all3367 initial source pixels; witness list includes extras and shared color failures only.','No original geometry or alpha modified.']),indent=2)+'\n');print('Original triangles',len(triangles))
