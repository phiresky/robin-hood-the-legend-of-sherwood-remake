"""Render saved source material with independently checked pixel camera mapping."""
from pathlib import Path
import sys,argparse,json,hashlib,math
ROOT=Path(__file__).resolve().parents[3]
p=argparse.ArgumentParser();p.add_argument('--shared-pool',required=True);p.add_argument('--candidate',required=True);args=p.parse_args(sys.argv[sys.argv.index('--')+1:])
D=ROOT/'level-editor/work/active/croisement02/log-trap-completion-oct13-v1';lane=D/args.candidate;out=lane/'native-camera-audit-v1';out.mkdir(exist_ok=True);assert not(out/'audit.json').exists()
model=lane/'source-projection/review-editable.blend';fit=json.loads((lane/'fit.json').read_text());sys.path.insert(0,str(ROOT/'level-editor/refinement'));import render_slots
render_slots.acquire(directory=args.shared_pool)
try:
 import bpy,numpy as np
 from mathutils import Vector
 from bpy_extras.object_utils import world_to_camera_view
 bpy.ops.wm.open_mainfile(filepath=str(model));sc=bpy.context.scene;cam=sc.camera
 import struct
 raw=(lane/f"{fit.get('pose_scope','transition-frame0')}-candidate.glb").read_bytes();n=struct.unpack_from('<I',raw,12)[0];doc=json.loads(raw[20:20+n]);translation=np.array(doc['nodes'][10]['translation']);S=math.sin(math.radians(35));C=math.cos(math.radians(35))
 center=np.array([518,0,559.5/S])+translation;center=Vector((center[0],-center[2],center[1]));ray=Vector((0,-C,S));cam.location=center+ray*900;cam.rotation_euler=(center-cam.location).to_track_quat('-Z','Y').to_euler();cam.data.ortho_scale=256;sc.render.resolution_x=256;sc.render.resolution_y=237;sc.render.resolution_percentage=100;sc.render.film_transparent=True;bpy.context.view_layer.update()
 checks=[]
 for point in ([390,0,441/S],[646,0,678/S],[518,80,(559.5+80*C)/S]):
  world=np.array(point)+translation;uv=world_to_camera_view(sc,cam,Vector((world[0],-world[2],world[1])));actual=[uv.x*256,(1-uv.y)*237];expected=[point[0]-390,point[2]*S-point[1]*C-441];error=float(np.max(abs(np.array(actual)-expected)));checks.append(dict(expected=expected,actual=actual,error=error))
 assert max(q['error']for q in checks)<.001,checks
 sc.render.filepath=str(out/'native-exact.png');bpy.ops.render.render(write_still=True)
 (out/'audit.json').write_text(json.dumps({'status':'CAMERA_MAPPING_VERIFIED_NATIVE_RENDER_REQUIRES_VISUAL_REVIEW','model_sha256':hashlib.sha256(model.read_bytes()).hexdigest(),'source_sha256':fit['source_sha256'],'camera_checks':checks,'orthographic_scale':256,'resolution':[256,237],'previous_native_render_invalid_reason':'Landscape image scale was237, not256, causing approximately8percent magnification.'},indent=2)+'\n')
finally:render_slots.release()
