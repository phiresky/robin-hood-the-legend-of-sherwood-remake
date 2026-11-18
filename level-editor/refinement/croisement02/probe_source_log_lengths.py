"""Test inferred far-end length without altering observed end centers or supports."""
from pathlib import Path
import argparse,json,ast,sys
import numpy as np
from scipy.spatial import ConvexHull
from PIL import Image,ImageDraw
R=Path(__file__).resolve().parents[3];D=R/'level-editor/work/active/croisement02/log-trap-completion-oct13-v1';p=argparse.ArgumentParser();p.add_argument('--shared-pool',required=True);p.add_argument('--axial-shift',action='store_true');p.add_argument('--front-cut',action='store_true');args=p.parse_args();source=D/'source-sized-cap-centers-v2';out=D/('source-sized-stub-front-cut-v1'if args.front_cut else'source-sized-stub-axial-diagnosis-v1'if args.axial_shift else'source-sized-length-diagnosis-v1');out.mkdir(exist_ok=True);assert not(out/'report.json').exists();f=json.loads((source/'fit.json').read_text());caps=[q for q in json.loads((D/'independent-static-trace-oct20-v1/review.json').read_text())['observations']if q['confidence']=='high'];shafts=[q for q in json.loads((D/'independent-static-shaft-oct20-v1/observations.json').read_text())['observations']if q['confidence']=='high'and q['associated_cap']in{q['id']for q in caps}];samples=[]
for q in caps:samples.extend([np.array(q['map_center_px'])+[dx,dy]for dy in(-2,0,2)for dx in(-2,0,2)])
for q in shafts:
 ends=np.array(q['map_coordinates']['axis_visible']);d=ends[1]-ends[0];n=np.array([-d[1],d[0]])/np.linalg.norm(d)
 for t in np.linspace(0,1,9):samples.extend([ends[0]+t*d+n*offset for offset in(-q['uncertainty_px'],0,q['uncertainty_px'])])
samples=np.array(samples);S=np.sin(np.deg2rad(35));C=np.cos(np.deg2rad(35));P=np.array([[1,0,0],[0,-C,S]]);view=np.array([0,S,C]);origins=samples@P;recipe=Path(__file__).with_name('fit_source_sized_log_pile.py');tree=ast.parse(recipe.read_text());exec(compile(ast.Module(body=[n for n in tree.body if isinstance(n,ast.FunctionDef)and n.name=='ray_hits'],type_ignores=[]),str(recipe),'exec'));axis=np.array(f['axis']);cross=np.array([axis[2],0,-axis[0]]);radius=f['radius'];angles=np.arange(32)*2*np.pi/32;ring=radius*(np.cos(angles)[:,None]*cross+np.sin(angles)[:,None]*np.array([0,1,0]));alpha=np.array(Image.open(f['source_image']))[:,:,3]>0;rows=[];sys.path.insert(0,str(R/'level-editor/refinement'));import render_slots
render_slots.acquire(directory=args.shared_pool)
try:
 for variable in (np.arange(12,32.001,.5)if args.front_cut else np.arange(0,12.001,.5)if args.axial_shift else np.arange(24,99,2)):
  length=32 if args.axial_shift else variable
  centers=np.array(f['centers']);lengths=np.array(f['lengths']);centers[9]+=axis*(lengths[9]-length)/2;lengths[9]=length
  if args.axial_shift:centers[9]+=axis*variable
  if args.front_cut:centers[9]-=axis*(32-length)
  owner,end=ray_hits(axis,centers,lengths,radius);capowners={q['id']:int(owner[i*9+4])for i,q in enumerate(caps)};counts={q['id']:int(np.any(owner[len(caps)*9+i*27:len(caps)*9+(i+1)*27].reshape(9,3)==capowners[q['associated_cap']],axis=1).sum())for i,q in enumerate(shafts)};im=Image.new('1',(256,237));dr=ImageDraw.Draw(im)
  for c,l in zip(centers,lengths):
   v=np.concatenate([c-axis*l/2+ring,c+axis*l/2+ring]);uv=v@P.T-[390,441];dr.polygon([tuple(p)for p in uv[ConvexHull(uv).vertices]],fill=1)
  mask=np.array(im);overlaps=[]
  for pair in f['support_pairs']:
   a,b=pair['pair'];a0=centers[a]@axis;b0=centers[b]@axis;overlaps.append(min(a0+lengths[a]/2,b0+lengths[b]/2)-max(a0-lengths[a]/2,b0-lengths[b]/2))
  rows.append({'body9_length':float(length),'body9_axial_shift':float(variable)if args.axial_shift else 0,'shaft_counts':counts,'distinct_observed_end_owners':len(set(capowners.values())),'all_cap_centers_hit_ends':bool(all(end[i*9+4]for i in range(len(caps)))),'missing':int((alpha&~mask).sum()),'extra':int((mask&~alpha).sum()),'minimum_support_overlap':float(min(overlaps))})
 report={'status':'PRIVATE_INFERRED_FAR_END_LENGTH_DIAGNOSIS','reason':'Body9 has no assigned high-confidence source cap; inherited shared98unit length occludes strongDshaft. Preserve nearend and every source-constrained body.','rows':rows};(out/'report.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps(sorted(rows,key=lambda q:(-q['shaft_counts']['shaft_D'],q['missing']))[:5],indent=2))
finally:render_slots.release()
