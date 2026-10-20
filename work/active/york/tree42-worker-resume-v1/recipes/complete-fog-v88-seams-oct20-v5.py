from pathlib import Path
import os,sys,json,hashlib,inspect,textwrap
assert os.environ.get('YORK_SAVED_READBACK_ADMITTED')=='1'
import bpy,numpy as np
from scipy.spatial import cKDTree
R=Path.cwd();L=R/'work/active/york/tree42-worker-resume-v1';F=L/'fog-v88-authorized-generation-oct20-v1';O=L/'fog-v88-seam-completion-oct20-v5';S=L/'legacy-unseen-fill-input-oct20-v1';H=S/'level-editor/blender/lincoln'
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
for r in json.loads((S/'transfer.json').read_text())['files']:assert sha(S/r['source'])==r['sha256']
sys.path.insert(0,str(H));import texture_unseen_fill as u;import global_reproject as gr
u.EDITOR=R/'level-editor';u.UNSEEN=F;u.GENERATION='generation-short-no-mask-with-lighting-openrouter-with-auxiliary';gr.COLLECTION='york Working';gr.SCENE='york Refinement'
P=L/'fog-v88-source-protection-input-oct20-v1';A=L/'fog-v88-adapter-input-oct20-v1';mainroot='/home/phire/data/dev/2026/robin-hood-the-legend-of-sherwood/'
for r in json.loads((P/'transfer.json').read_text())['files']:assert sha(P/r['path'])==r['sha256']
def rebound(path):
 assert str(path).startswith(mainroot);out=P/str(path)[len(mainroot):];assert out.exists(),out;return out
code=inspect.getsource(u.fill_target);needle='neutral &= target.in_region(obj, positions)';assert code.count(needle)==1;code=code.replace(needle,needle+'\n                neutral &= allowed[image.name][rows, cols]');exec(compile(code,__file__,'exec'),u.__dict__)
shade=textwrap.dedent(inspect.getsource(u.Target.shade));needle='kind, texel, self.normals[tri], self.face_normals[tri], self.gr)';assert shade.count(needle)==1;shade=shade.replace(needle,needle+'\n            name=self.images[image_id].name\n            unknown[chosen] &= np.all(texel==original[name][row,col],axis=1) & (protected_flags[name][row,col]!=1)\n            for rr,cc in zip(row[unknown[chosen]],col[unknown[chosen]]): requested.setdefault(name,set()).add((int(rr),int(cc)))');exec(compile(shade,__file__,'exec'),u.__dict__);u.Target.shade=u.shade
asset_results=[]
for row in json.loads((F/'launch-manifest.json').read_text())['rows']:
 aid=row['asset'];p=F/aid;manifest=json.loads((p/'views.json').read_text());worker=next((L/'fog-dependent-inputs-oct20-v1').rglob(aid+'/worker.blend'));assert sha(worker)==manifest['worker_sha256']
 for pin in row['pins']:assert sha(R/pin['path'])==pin['sha256'],pin['path']
 approval_path=next(P.rglob(('approved-generation-v2' if 'door01' in aid else 'approved-generation-v3')+'/'+aid+'/approval.json'));old=json.loads(approval_path.read_text());receipt=rebound(old['receipt']);assert sha(receipt)==old['receipt_sha256'];card=next(c for c in json.loads(receipt.read_text())['cards']if c['id']==aid+'--texture-input');original_worker=rebound(card['model']);assert sha(original_worker)==old['model_sha256'];bpy.ops.wm.open_mainfile(filepath=str(original_worker));original={im.name:gr.read_image(im).copy() for im in bpy.data.images if im.type=='IMAGE'and im.size[0]and im.packed_file};proof=json.loads(next(P.rglob('supplemental-baked-v1/'+aid+'/protection.json')).read_text());replay=rebound(str(Path(proof['source']).parent/'exact-source-audit/projection-replay.json'));flags={}
 for rr in json.loads(replay.read_text())['objects']:
  if 'texel_provenance'in rr:
   prov=rr['texel_provenance'];path=rebound(prov['path']);assert sha(path)==prov['sha256'];flags[rr['object']+' / owned fog-door-source']=np.load(path)['ownership']
 worker=L/'fog-v88-saved-bake-oct20-v3'/aid/'worker.blend'
 previous_report=json.loads((L/'fog-v88-saved-bake-oct20-v3/report.json').read_text());assert any(r['worker_out_sha256']==sha(worker) for r in previous_report['rows'])
 gr.OWNERSHIP_LABEL='fog-door-source';bpy.ops.wm.open_mainfile(filepath=str(worker));expected_names=set(manifest['display_objects']);scenes=[s for s in bpy.data.scenes if expected_names <= set(s.objects.keys())];assert scenes;chosen=bpy.context.scene if bpy.context.scene in scenes else scenes[0];assert bpy.context.scene in scenes or len(scenes)==1;bpy.context.window.scene=chosen;gr.SCENE=chosen.name;collections=[c for c in bpy.data.collections if expected_names <= set(c.all_objects.keys())];assert collections;gr.COLLECTION=min(collections,key=lambda c:len(c.all_objects)).name;print('Bound saved scene/collection',gr.SCENE,gr.COLLECTION,flush=True);scene=u.full_scene(gr);geometry=u.geometry_record(scene)
 before={im.name:gr.read_image(im).copy() for im in bpy.data.images if im.type=='IMAGE' and im.size[0] and im.packed_file}
 allowed={name:np.all(before[name]==original[name],axis=2)&(flag!=1)for name,flag in flags.items()};u.allowed=allowed;u.original=original;u.protected_flags=flags
 u.requested={};dest=O/aid;dest.mkdir();u.render_actual(aid,scene,gr,dest/'before');requested=u.requested;target=u.Target(manifest['target'],scene,gr)
 reports=[];resolved=set();allowed={}
 for rec in target.receivers:
  obj=rec['object']
  vertices=[tuple(round(float(v),6) for v in vert.co) for vert in obj.data.vertices];lookup={v:i for i,v in enumerate(sorted(set(vertices)))};welded=[lookup[v]for v in vertices];parent=list(range(len(lookup)))
  def root(x):
   while parent[x]!=x:parent[x]=parent[parent[x]];x=parent[x]
   return x
  for poly in obj.data.polygons:
   ids=[welded[i]for i in poly.vertices]
   for i in ids[1:]:parent[root(i)]=root(ids[0])
  component=[root(welded[poly.vertices[0]])for poly in obj.data.polygons]
  for slot in sorted(set(rec['slots'].tolist())):
   entry=u.fillable(scene,obj,slot)
   if entry is None:continue
   binding,kind=entry;im=binding['image'];atlas=gr.read_image(im);name=im.name
   if name not in requested:continue
   unchanged=np.all(atlas==original[name],axis=2);neutral_authority=unchanged&(flags[name]!=1);allow=np.zeros(atlas.shape[:2],bool);uv=gr.slot_uvs(obj,binding['uv'])
   islands=list(gr.islands(rec,uv,im.size,lambda group,s=slot:rec['slots'][group[0]]==s));pools={}
   for face,rows,cols,points,normals,inside in islands:
    neutral=u.island_unknown(kind,atlas,rows,cols,normals,rec['face_normals'][face],gr)&neutral_authority[rows,cols];good=(~neutral)&inside;key=(component[face],int(obj.data.polygons[face].material_index))
    if good.any():pools.setdefault(key,[]).append((points[good],before[name][rows[good],cols[good]]))
   pools={key:(cKDTree(np.concatenate([x[0]for x in pairs])),np.concatenate([x[1]for x in pairs]))for key,pairs in pools.items()}
   for face,rows,cols,points,normals,inside in islands:
    neutral=u.island_unknown(kind,atlas,rows,cols,normals,rec['face_normals'][face],gr)&neutral_authority[rows,cols]
    wanted=np.array([(int(r),int(c))in requested[name]for r,c in zip(rows,cols)],dtype=bool)&neutral
    if not wanted.any():continue
    good=(~neutral)&inside
    key=(component[face],int(obj.data.polygons[face].material_index));dist=np.full(int(wanted.sum()),np.inf);colors=np.zeros((len(dist),4),np.uint8);scope='same-face <=3.25; welded same-component/material <=2'
    if good.any():
     tree=cKDTree(points[good]);dd,idx=tree.query(points[wanted]);take=dd<=3.25;dist[take]=dd[take];colors[take]=before[name][rows[good],cols[good]][idx[take]]
    if key in pools:
     tree,donors=pools[key];dd,idx=tree.query(points[wanted]);take=(dd<=2)&(dd<dist);dist[take]=dd[take];colors[take]=donors[idx[take]]
    take=np.isfinite(dist);rr=rows[wanted][take];cc=cols[wanted][take];atlas[rr,cc]=colors[take];allow[rr,cc]=True;resolved.update((name,int(r),int(c))for r,c in zip(rr,cc));reports.append({'object':obj.name,'face':face,'component':key[0],'material_index':key[1],'scope':scope,'requested':int(wanted.sum()),'filled':int(take.sum()),'interior_filled':int(inside[wanted][take].sum()),'padding_filled':int((~inside[wanted][take]).sum()),'accepted_distances_world':dist[take].tolist(),'excluded':int((~take).sum())})
   diff=np.any(atlas!=before[name],axis=2);assert not np.any(diff&~allow);assert not np.any(diff&~neutral_authority);gr.write_image(im,atlas);allowed[name]=allow
 result={'asset':aid,'seam_rows':reports,'requested_unique':sum(map(len,requested.values())),'resolved_unique':len(resolved),'totals':{'bounded_seam_filled':len(resolved)}}
 assert u.geometry_record(u.full_scene(gr))==geometry
 after={im.name:gr.read_image(im).copy() for im in bpy.data.images if im.name in before}
 checks=[]
 for name,a in before.items():
  b=after[name];diff=np.any(a!=b,axis=2);permit=allowed.get(name,np.zeros(diff.shape,dtype=bool));assert not np.any(diff&~permit),name
  checks.append({'image':name,'changed_pixels':int(diff.sum()),'protected_source_and_prior_pixels_changed':0,'before_rgba_sha256':hashlib.sha256(a.tobytes()).hexdigest(),'after_rgba_sha256':hashlib.sha256(b.tobytes()).hexdigest()})
 out=dest/'worker.blend';bpy.ops.wm.save_as_mainfile(filepath=str(out));bpy.ops.wm.open_mainfile(filepath=str(out));bpy.context.window.scene=bpy.data.scenes[gr.SCENE];scene=u.full_scene(gr);assert u.geometry_record(scene)==geometry
 for name,a in after.items():assert np.array_equal(gr.read_image(bpy.data.images[name]),a),name
 u.requested={};result.update(u.render_actual(aid,scene,gr,dest));result['residual_unique_texels']=sum(map(len,u.requested.values()));result.update(worker_in=str(worker),worker_in_sha256=sha(worker),worker_out=str(out),worker_out_sha256=sha(out),images=checks,saved_reload_geometry_and_rgba_equal=True,original_worker_sha256=sha(original_worker),protection_rule='Only still-neutral texels equal to original atlas and source ownership !=1; all prior pixels including gray protected')
 asset_results.append(result);(O/'report.json').write_text(json.dumps({'status':'BAKED_RELOADED_PENDING_VISUAL_REVIEW','rows':asset_results,'final_texture_approval':'pending','canonical_writes':False},indent=2)+'\n');print(aid,result['totals'],flush=True)
