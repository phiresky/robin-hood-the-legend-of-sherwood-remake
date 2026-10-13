from pathlib import Path
import json,struct,math
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
B=Path(__file__).resolve().parent;O=B/'source-ownership-v20';ns={'__file__':str(B/'classify-rays.py')};exec((B/'classify-rays.py').read_text().split('rows=[]\nfor phase')[0],ns)
def points(folder,phase):
 raw=(B/f'{folder}/phase-{phase:02}.glb').read_bytes();n=struct.unpack_from('<I',raw,12)[0];g=json.loads(raw[20:20+n]);blob=raw[28+n:]
 def acc(i):
  a=g['accessors'][i];v=g['bufferViews'][a['bufferView']];return np.frombuffer(blob,dtype={5126:'<f4',5123:'<u2',5125:'<u4'}[a['componentType']],count=a['count']*{'SCALAR':1,'VEC3':3}[a['type']],offset=v.get('byteOffset',0)).reshape(a['count'],-1).astype(float)
 p=g['meshes'][0]['primitives'][2];i=acc(p['indices']).astype(int).reshape(-1,3)[[3246,3247]];pos=acc(p['attributes']['POSITION'])+(acc(p['targets'][phase-1]['POSITION'])if phase else 0);w=(np.c_[pos,np.ones(len(pos))]@ns['world'][0].T)[:,:3];return w[i]
fig,axs=plt.subplots(4,4,figsize=(14,12));a=math.radians(35)
for phase,ax in enumerate(axs.flat):
 if phase>=14:ax.axis('off');continue
 for folder,color,label in [('observed-front-subdivision-v19','#ce5225','Previous'),('source-ownership-v20','#187dae','Rigid inferred back')]:
  for k,t in enumerate(points(folder,phase)):
   xy=np.c_[t[:,0]-594,t[:,2]*math.sin(a)-t[:,1]*math.cos(a)-659];xy=np.r_[xy,xy[:1]];ax.plot(xy[:,0],xy[:,1],color=color,label=label if k==0 else None,lw=1)
 ax.set_title(f'Pose {phase} — source camera');ax.set_aspect('equal');ax.invert_yaxis();ax.grid(alpha=.2)
 if phase==7:ax.scatter([99.5],[149.5],s=14,c='black',marker='x')
axs.flat[0].legend(fontsize=7);fig.suptitle('Geometry diagram only: same two triangles, same UVs, rigid base shape following existing centroid\nNo raster render or appearance approval implied');fig.tight_layout();fig.savefig(O/'geometry-motion-diagram.png',dpi=130);plt.close(fig)
report=json.loads((B/'source-ownership-v20-cpu-audit/report.json').read_text());contact=json.loads((B/'source-ownership-card-contact-v20/report.json').read_text());construction=json.loads((O/'construction.json').read_text());summary={'status':'HOLD_STATIC_COMPOSITION_AND_OUTSIDE_PRESERVATION','native_rgba_cpu_all14_exact':all(r['native_new_bad']==0 for r in report['rows']),'qualified_wood_point':{'xy':[245,130],'old_encoded_depth':55094,'v12_encoded_depth':58521,'v20_encoded_depth':55094,'rgba':[132,81,0,255],'front1739_geometry_changed':False},'new_card_contacts':sum(r['new_contacts']for r in contact['unique_phases']),'max_card_displacement':max(r['maximum_displacement']for r in construction['phases'][0]['motions']),'scope_limits':['CPU4bit approximation is calibrated by actual GPU capabilities, but new model has not been captured.','Source-only atlas restores qualified receiver visibility; static native background appearance needs a separately owned physical receiver.','Remaining outside changes are not waived: all14 scope results in sibling CPU report.','New card is two triangles with one topology, rigid base shape per pose and no per-pose tessellation; no hidden pixel masks added.'],'rows':[{'phase':r['phase'],'native_bad':r['native_new_bad'],'static_bad':len(r['static_source_rgba_mismatches']),'unimplicated_rgba':r['unimplicated_rgba_changes'],'unimplicated_depth':r['unimplicated_depth_over_1e_minus4']}for r in report['rows']]};(O/'review-summary.json').write_text(json.dumps(summary,indent=2)+'\n');print(json.dumps(summary,indent=2))
