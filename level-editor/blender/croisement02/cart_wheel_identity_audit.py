"""Read saved cart wheel dimensions and source-camera role coordinates without edits."""
import argparse,hashlib,json,math,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3]
sys.path.insert(0,str(ROOT/'level-editor/refinement'))
from render_slots import acquire,release

def main():
 p=argparse.ArgumentParser();p.add_argument('--pool',required=True);a=p.parse_args(sys.argv[sys.argv.index('--')+1:]);base=ROOT/'level-editor/work/active/croisement02';out=base/'cart-motion-completion-oct13-v1/north-cart/wheel-identity-audit-v1';out.mkdir(exist_ok=False);acquire(directory=a.pool)
 try:
  import bpy,numpy as np
  paths={'initial':base/'restart2-textures/batch-v6-texture-approval-v1/croisement02-north-cart-initial-physical/00-worker.blend','terminal':base/'cart-motion-completion-oct13-v1/north-cart/box-geometry-candidate-v1/candidate.blend'};result={}
  for label,path in paths.items():
   bpy.ops.wm.open_mainfile(filepath=str(path));bpy.context.view_layer.update();rows=[]
   for o in bpy.context.scene.objects:
    if o.type!='MESH' or 'rim' not in o.name.lower():continue
    verts=np.array([list(o.matrix_world@v.co)for v in o.data.vertices]);c=(verts.min(0)+verts.max(0))/2;_,_,axes=np.linalg.svd(verts-c,full_matrices=False);coords=(verts-c)@axes.T;extents=np.ptp(coords,axis=0);proj=np.column_stack((verts[:,0],-verts[:,1]*math.sin(math.radians(35))-verts[:,2]*math.cos(math.radians(35))))
    rows.append(dict(name=o.name,vertices=len(verts),world_center=c.tolist(),world_bounds=[verts.min(0).tolist(),verts.max(0).tolist()],principal_extents=extents.tolist(),plane_normal=axes[2].tolist(),source_projection_bounds=[proj.min(0).tolist(),proj.max(0).tolist()],source_projection_center=[float(c[0]),float(-c[1]*math.sin(math.radians(35))-c[2]*math.cos(math.radians(35)))],matrix_world=[list(r)for r in o.matrix_world]))
   result[label]=dict(path=str(path.relative_to(ROOT)),sha256=hashlib.sha256(path.read_bytes()).hexdigest(),wheels=rows)
  (out/'audit.json').write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(result))
 finally:release()
if __name__=='__main__':main()
