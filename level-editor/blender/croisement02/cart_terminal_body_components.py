"""Check whether terminal body mesh names conceal multiple physical components."""
import argparse,json,sys,hashlib
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3];sys.path.insert(0,str(ROOT/'level-editor/refinement'))
from render_slots import acquire,release
p=argparse.ArgumentParser();p.add_argument('--pool',required=True);a=p.parse_args(sys.argv[sys.argv.index('--')+1:]);B=ROOT/'level-editor/work/active/croisement02/cart-motion-completion-oct13-v1/north-cart';O=B/'terminal-body-components-v1';O.mkdir(exist_ok=False);acquire(directory=a.pool)
try:
 import bpy,numpy as np
 src=B/'box-texture-bake-v8/candidate-ready.blend';bpy.ops.wm.open_mainfile(filepath=str(src));rows=[]
 for name in ['Broken notched bed','Jagged standing front panel','Torn finite canopy shell','Retained cabin side behind drapes']:
  obj=bpy.context.scene.objects[name];points=np.array([list(obj.matrix_world@v.co)for v in obj.data.vertices]);parents=list(range(len(points)))
  def find(i):
   while parents[i]!=i:parents[i]=parents[parents[i]];i=parents[i]
   return i
  def union(i,j):parents[find(i)]=find(j)
  seen={}
  for i,key in enumerate(map(tuple,np.round(points,4))):
   if key in seen:union(i,seen[key])
   else:seen[key]=i
  for f in obj.data.polygons:
   for v in f.vertices[1:]:union(f.vertices[0],v)
  groups={}
  for i in range(len(points)):groups.setdefault(find(i),[]).append(i)
  components=[]
  for indices in groups.values():
   pts=points[indices];_,_,vh=np.linalg.svd(pts-pts.mean(0),full_matrices=False);components.append({'vertices':len(indices),'bounds':[pts.min(0).tolist(),pts.max(0).tolist()],'pca_extent':np.ptp(pts@vh.T,axis=0).tolist()})
  rows.append({'name':name,'components_weld_1e_minus4':sorted(components,key=lambda x:-x['vertices'])})
 (O/'report.json').write_text(json.dumps({'source_sha256':hashlib.sha256(src.read_bytes()).hexdigest(),'rows':rows,'limits':['Vertex coordinate welding at1e-4 is diagnostic only; no geometry mutation.','Connectedness alone does not establish one physical material piece or legitimate fracture correspondence.']},indent=2)+'\n')
finally:release()
