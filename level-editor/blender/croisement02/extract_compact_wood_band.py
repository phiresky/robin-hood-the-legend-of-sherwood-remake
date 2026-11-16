"""Read exact bounded branch-band geometry for CPU anatomical refinement."""
import hashlib,json,sys,shutil
from pathlib import Path
import bpy,numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parent))
import extract_wood_collars as old
from render_slots import acquire,release

def main():
 output=old.OUT/'wood-sweep-cpu-review/retained-step32-v3'
 if output.exists():raise FileExistsError(output)
 relative,digest,node,_=old.INPUTS[32];model=old.OUT/relative/'model.blend'
 assert old.sha(model)==digest
 acquire(slots=2)
 try:
  assert int(next(x.split()[1] for x in Path('/proc/meminfo').read_text().splitlines() if x.startswith('MemAvailable:')))*1024>=6*1024**3
  assert shutil.disk_usage(output.parent).free>=10*1024**3
  bpy.ops.wm.open_mainfile(filepath=str(model));bpy.context.view_layer.update()
  matches=[o for o in bpy.data.collections['Croisement02 Working'].all_objects if o.type=='MESH' and o.get('asset_group')=='croisement02-tree-32' and o.get('source_node')==node and o.get('projection_component')!='crown']
  assert len(matches)==1;obj=matches[0];obj.data.calc_loop_triangles()
  vertices=np.array([obj.matrix_world@v.co for v in obj.data.vertices],dtype=np.float64)
  allfaces=np.array([t.vertices[:] for t in obj.data.loop_triangles],dtype=np.int32)
  z=vertices[allfaces,2];selected=(z.min(1)<=165)&(z.max(1)>=135);faces=allfaces[selected]
  assert len(faces)<=150000
  ids=np.unique(faces);mapping=np.full(len(vertices),-1,np.int32);mapping[ids]=np.arange(len(ids))
  cuts=[old.extract(obj,z) for z in [135.,145.,155.]]
  output.mkdir();np.savez_compressed(output/'band.npz',vertices=vertices[ids],faces=mapping[faces],original_vertex_ids=ids,original_triangle_ids=np.flatnonzero(selected))
  assert (output/'band.npz').stat().st_size<=8*1024**2
  record=dict(tree=32,worker=str(model.parent),model_sha256=digest,source_node=node,object=obj.name,cuts=cuts)
  report=dict(status='READ ONLY: exact retained band, no saved model or approval',records=[record],band=dict(lower=135,upper=165,vertices=len(ids),triangles=len(faces),path=str(output/'band.npz'),sha256=old.sha(output/'band.npz')),recipe_sha256=old.sha(Path(__file__)))
  (output/'report.json').write_text(json.dumps(report,indent=2)+'\n')
  assert old.sha(model)==digest
  print(output,len(ids),len(faces))
 finally:release()
if __name__=='__main__':main()
