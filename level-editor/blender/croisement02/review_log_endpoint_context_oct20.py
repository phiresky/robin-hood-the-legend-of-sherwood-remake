"""Render the saved endpoint with pinned bank and tree context."""
from pathlib import Path
import sys,json,shutil
import bpy
from mathutils import Vector
R=Path.cwd();sys.path[:0]=[str(R/'level-editor/refinement'),str(R/'level-editor/refinement/blender')]
from render_slots import acquire,release
from render_multiview_asset import render
D=R/'level-editor/work/active/croisement02/log-trap-completion-oct13-v1';E=D/'eighteen-endpoint-review-oct20-v1';O=D/'eighteen-endpoint-context-oct20-v3';O.mkdir(exist_ok=False)
acquire(directory=Path('/home/phire/data/dev/2026/robin-hood-the-legend-of-sherwood/level-editor/work/needs-review/lincoln-refinement/render-slots'))
try:
 assert shutil.disk_usage(R).free>10*1024**3
 bpy.ops.wm.open_mainfile(filepath=str(E/'model.blend'));frames=json.loads((E/'frames.json').read_text());scene=bpy.data.scenes[frames['scene_name']];bpy.context.window.scene=scene
 bank=D/'root-bank-transfer-oct20-v1';tree=D/'root-native-composition-transfer-oct20-v1/tree30';manifest=json.loads((tree/'manifest.json').read_text())
 for path,origin in [(bank/'model.glb',json.loads((bank/'asset.json').read_text())['source_origin_scene']),(tree/'3d-assets/croisement02/croisement02-tree-30/model.glb',manifest['descriptor_source_origin_scene'])]:
  before=set(bpy.data.objects);bpy.ops.import_scene.gltf(filepath=str(path));new=set(bpy.data.objects)-before
  for obj in new:
   if obj.parent not in new:obj.location+=Vector(origin)
   if obj.type=='MESH':
    obj['asset_group']=frames['asset_id'];obj.hide_render=(path!=bank/'model.glb' and 'wood 116' not in obj.name)
 bpy.ops.mesh.primitive_plane_add(size=1600,location=(518,-1100,-.01));floor=bpy.context.object;floor.name='Diagnostic ground level zero';floor['asset_group']=frames['asset_id'];mat=bpy.data.materials.new('Diagnostic slate ground');mat.diffuse_color=(.035,.075,.12,1);mat.use_nodes=True;mat.node_tree.nodes.get('Principled BSDF').inputs['Base Color'].default_value=(.035,.075,.12,1);floor.data.materials.append(mat)
 bpy.context.view_layer.update();frames['scope']='Pinned bank and tree wood context for endpoint geometry. Foliage excluded to expose contacts. Slate plane marks the implicit zero-height ground; gray contact surfaces need later texture fill.';(O/'frames.json').write_text(json.dumps(frames,indent=2)+'\n');render(O/'frames.json',O/'actual',modes=('textured',),width=384)
finally:release()
