from pathlib import Path
import os,sys,json,hashlib,inspect,textwrap
assert os.environ.get('YORK_SAVED_READBACK_ADMITTED')=='1'
import bpy,numpy as np
from scipy.spatial import cKDTree
from PIL import Image
R=Path.cwd();L=R/'work/active/york/tree42-worker-resume-v1';F=L/'fog-v88-authorized-generation-oct20-v1';O=L/'fog-v88-visible-subsample-completion-oct20-v11';S=L/'legacy-unseen-fill-input-oct20-v1';H=S/'level-editor/blender/lincoln'
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
for r in json.loads((S/'transfer.json').read_text())['files']:assert sha(S/r['source'])==r['sha256']
sys.path.insert(0,str(H));import texture_unseen_fill as u;import global_reproject as gr
u.EDITOR=R/'level-editor';u.UNSEEN=F;u.GENERATION='generation-short-no-mask-with-lighting-openrouter-with-auxiliary';gr.COLLECTION='york Working';gr.SCENE='york Refinement'
P=L/'fog-v88-source-protection-input-oct20-v1';A=L/'fog-v88-adapter-input-oct20-v1';mainroot='/home/phire/data/dev/2026/robin-hood-the-legend-of-sherwood/'
for r in json.loads((P/'transfer.json').read_text())['files']:assert sha(P/r['path'])==r['sha256']
def rebound(path):
 assert str(path).startswith(mainroot);out=P/str(path)[len(mainroot):];assert out.exists(),out;return out
code=inspect.getsource(u.fill_target);needle='neutral &= target.in_region(obj, positions)';assert code.count(needle)==1;code=code.replace(needle,needle+'\n                neutral &= allowed[image.name][rows, cols]');exec(compile(code,__file__,'exec'),u.__dict__)
shade=textwrap.dedent(inspect.getsource(u.Target.shade));needle='kind, texel, self.normals[tri], self.face_normals[tri], self.gr)';assert shade.count(needle)==1;shade=shade.replace(needle,needle+'\n            name=self.images[image_id].name\n            unknown[chosen] &= np.all(texel==original[name][row,col],axis=1) & (protected_flags[name][row,col]!=1)\n            for rr,cc,xx,yy,nn in zip(row[unknown[chosen]],col[unknown[chosen]],gx[chosen][unknown[chosen]],gy[chosen][unknown[chosen]],self.normals[tri][unknown[chosen]]): samples.append((name,int(rr),int(cc),int(xx)//SS,int(yy)//SS,tuple(camera.matrix.ravel()),float(abs(nn@camera.toward))))');exec(compile(shade,__file__,'exec'),u.__dict__);u.Target.shade=u.shade
asset_results=[]
for row in json.loads((F/'launch-manifest.json').read_text())['rows']:
 aid=row['asset'];p=F/aid;manifest=json.loads((p/'views.json').read_text());worker=next((L/'fog-dependent-inputs-oct20-v1').rglob(aid+'/worker.blend'));assert sha(worker)==manifest['worker_sha256']
 for pin in row['pins']:assert sha(R/pin['path'])==pin['sha256'],pin['path']
 approval_path=next(P.rglob(('approved-generation-v2' if 'door01' in aid else 'approved-generation-v3')+'/'+aid+'/approval.json'));old=json.loads(approval_path.read_text());receipt=rebound(old['receipt']);assert sha(receipt)==old['receipt_sha256'];card=next(c for c in json.loads(receipt.read_text())['cards']if c['id']==aid+'--texture-input');original_worker=rebound(card['model']);assert sha(original_worker)==old['model_sha256'];bpy.ops.wm.open_mainfile(filepath=str(original_worker));original={im.name:gr.read_image(im).copy() for im in bpy.data.images if im.type=='IMAGE'and im.size[0]and im.packed_file};proof=json.loads(next(P.rglob('supplemental-baked-v1/'+aid+'/protection.json')).read_text());replay=rebound(str(Path(proof['source']).parent/'exact-source-audit/projection-replay.json'));flags={}
 for rr in json.loads(replay.read_text())['objects']:
  if 'texel_provenance'in rr:
   prov=rr['texel_provenance'];path=rebound(prov['path']);assert sha(path)==prov['sha256'];flags[rr['object']+' / owned fog-door-source']=np.load(path)['ownership']
 worker=L/'fog-v88-visible-subsample-completion-oct20-v10'/aid/'worker.blend'
 previous_report=json.loads((L/'fog-v88-visible-subsample-completion-oct20-v10/report.json').read_text());assert any(r['worker_out_sha256']==sha(worker) for r in previous_report['rows'])
 gr.OWNERSHIP_LABEL='fog-door-source';bpy.ops.wm.open_mainfile(filepath=str(worker));expected_names=set(manifest['display_objects']);scenes=[s for s in bpy.data.scenes if expected_names <= set(s.objects.keys())];assert scenes;chosen=bpy.context.scene if bpy.context.scene in scenes else scenes[0];assert bpy.context.scene in scenes or len(scenes)==1;bpy.context.window.scene=chosen;gr.SCENE=chosen.name;collections=[c for c in bpy.data.collections if expected_names <= set(c.all_objects.keys())];assert collections;gr.COLLECTION=min(collections,key=lambda c:len(c.all_objects)).name;print('Bound saved scene/collection',gr.SCENE,gr.COLLECTION,flush=True);scene=u.full_scene(gr);geometry=u.geometry_record(scene)
 before={im.name:gr.read_image(im).copy() for im in bpy.data.images if im.type=='IMAGE' and im.size[0] and im.packed_file}
 allowed={name:np.all(before[name]==original[name],axis=2)&(flag!=1)for name,flag in flags.items()};u.allowed=allowed;u.original=original;u.protected_flags=flags
 u.samples=[];dest=O/aid;dest.mkdir();u.render_actual(aid,scene,gr,dest/'before');samples=list(u.samples);sheet=np.array(Image.open(F/aid/u.GENERATION/'generated-preserved.png').convert('RGBA'));mask=np.array(Image.open(F/aid/'mask.png').convert('RGBA'))[:,:,3]==0;solid=np.array(Image.open(F/aid/'solid.png').convert('RGBA'))[:,:,3]>0;view_by_matrix={tuple(np.array(v['camera_matrix_world']).ravel()):v for v in manifest['views']};picked={};rejected=0
 for name,rr,cc,x,y,matrix,score in samples:
  v=view_by_matrix[matrix];xx=x+v['crop']['left'];yy=y+v['crop']['top'];key=(name,rr,cc)
  if not(mask[yy,xx] and solid[yy,xx]):rejected+=1;continue
  if score>0 and (key not in picked or score>picked[key][0]):picked[key]=(score,sheet[yy,xx,:3].copy(),v['index'],xx,yy)
 allowed={name:np.zeros(a.shape[:2],bool)for name,a in before.items()};atlases={name:a.copy()for name,a in before.items()};audit=[]
 for (name,rr,cc),(score,rgb,vi,xx,yy) in picked.items():
  assert np.array_equal(before[name][rr,cc],original[name][rr,cc]) and flags[name][rr,cc]!=1;atlases[name][rr,cc,:3]=rgb;allowed[name][rr,cc]=True;audit.append({'image':name,'texel':[rr,cc],'view':vi,'sheet_pixel':[xx,yy],'facing':score})
 for name,atlas in atlases.items():
  if np.any(atlas!=before[name]):gr.write_image(bpy.data.images[name],atlas)
 result={'asset':aid,'visible_subsample_replay':audit,'requested_unique':len(set((x[0],x[1],x[2])for x in samples)),'resolved_unique':len(picked),'samples_outside_approved_editable_mask':rejected,'sampling_scope':'Exact visible raster subsamples inside approved editable silhouette; choose highest facing among actual visible samples, including grazing views; no atlas-center extrapolation','totals':{'approved_visible_sample_texels':len(picked)}}
 assert u.geometry_record(u.full_scene(gr))==geometry
 after={im.name:gr.read_image(im).copy() for im in bpy.data.images if im.name in before}
 checks=[]
 for name,a in before.items():
  b=after[name];diff=np.any(a!=b,axis=2);permit=allowed.get(name,np.zeros(diff.shape,dtype=bool));assert not np.any(diff&~permit),name
  checks.append({'image':name,'changed_pixels':int(diff.sum()),'protected_source_and_prior_pixels_changed':0,'before_rgba_sha256':hashlib.sha256(a.tobytes()).hexdigest(),'after_rgba_sha256':hashlib.sha256(b.tobytes()).hexdigest()})
 out=dest/'worker.blend';bpy.ops.wm.save_as_mainfile(filepath=str(out));bpy.ops.wm.open_mainfile(filepath=str(out));bpy.context.window.scene=bpy.data.scenes[gr.SCENE];scene=u.full_scene(gr);assert u.geometry_record(scene)==geometry
 for name,a in after.items():assert np.array_equal(gr.read_image(bpy.data.images[name]),a),name
 u.samples=[];result.update(u.render_actual(aid,scene,gr,dest));result['residual_unique_texels']=len(set((x[0],x[1],x[2])for x in u.samples));result.update(worker_in=str(worker),worker_in_sha256=sha(worker),worker_out=str(out),worker_out_sha256=sha(out),images=checks,saved_reload_geometry_and_rgba_equal=True,original_worker_sha256=sha(original_worker),protection_rule='Only still-neutral texels equal to original atlas and source ownership !=1; all prior pixels including gray protected')
 asset_results.append(result);(O/'report.json').write_text(json.dumps({'status':'BAKED_RELOADED_PENDING_VISUAL_REVIEW','rows':asset_results,'final_texture_approval':'pending','canonical_writes':False},indent=2)+'\n');print(aid,result['totals'],flush=True)
