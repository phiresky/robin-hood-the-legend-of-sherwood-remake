from pathlib import Path
import os,sys,json,hashlib
assert os.environ.get('YORK_SAVED_READBACK_ADMITTED')=='1'
R=Path.cwd();L=R/'work/active/york/tree42-worker-resume-v1';D=L/'three-preview-repair-oct20-v1/3d-assets';O=L/'three-preview-review-oct20-v1'
sys.path.insert(0,str(R/'level-editor/refinement/blender'))
import bpy,lossy_assets as la
rows=[]
for entry in json.loads((D/'index.json').read_text())['assets']:
 bpy.ops.wm.read_factory_settings(use_empty=True);scene=bpy.context.scene;scene.render.engine='CYCLES';scene.cycles.samples=8;scene.render.film_transparent=False;scene.render.image_settings.file_format='PNG';scene.view_settings.view_transform='Standard';scene.view_settings.look='None';scene.world=bpy.data.worlds.new('Review navy');scene.world.use_nodes=True;scene.world.node_tree.nodes['Background'].inputs['Color'].default_value=(.025,.025,.04,1)
 d=O/entry['id'];groups={};pins={}
 for key in ['model','lossy_model','preview_model']:
  path=D/entry[key];pins[key]=hashlib.sha256(path.read_bytes()).hexdigest();doc,binary,_=la.read_glb(path);images=la.load_images(doc,binary,d/key/'images',base=path.parent,decode_avif=key!='model');collection=bpy.data.collections.new(key);scene.collection.children.link(collection);objects,_=la.build_objects(doc,binary,images,collection,key)
  hidden={n['mesh']for n in doc.get('nodes',[])if'mesh'in n and n.get('extras',{}).get('reveal_show_when_applied')}
  groups[key]=[o for o in objects if o['gltf_mesh'] not in hidden]
  for ob in objects:ob.hide_render=True
 args=la.default_settings();args.render_scale=1;args.render_max=384;cameras,scale,bounds=la.cameras_for(scene,groups['model'],args)
 for key,objects in groups.items():la.render_views(scene,cameras,d/key/'views',objects,[o for other,obs in groups.items()if other!=key for o in obs])
 for key in ['lossy_model','preview_model']:
  receipt=json.loads((D/(entry[key]+'.receipt.json')).read_text());source_key='model'if key=='lossy_model'else'lossy_model';assert receipt['source']==pins[source_key]and receipt['output']==pins[key]
 rows.append({'id':entry['id'],'pins':pins,'views_per_variant':8,'source_first':True,'covered_state_only':True})
(O/'report.json').write_text(json.dumps({'status':'RENDERED_PENDING_VISUAL_REVIEW','rows':rows,'canonical_writes':False},indent=2)+'\n')
