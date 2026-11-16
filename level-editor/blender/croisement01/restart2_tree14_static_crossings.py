"""Retain traced static crossing details on small source-aligned curved receivers."""
import json
import math
from pathlib import Path
import shutil
import sys

import bpy
import numpy as np
from PIL import Image
from mathutils import Vector
from mathutils.bvhtree import BVHTree

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT/'level-editor/refinement'),str(ROOT/'level-editor/refinement/blender'),str(ROOT/'level-editor/blender/leicester')]
from render_slots import acquire
from evidence_io import sha
from foliage_trees import geometry_hash, material
from render_multiview_asset import render

BASE = ROOT/'level-editor/work/active/croisement01/restart2'
OLD = BASE/'tree14-whole-tree-v2'
OUT = BASE/'tree14-whole-tree-v3'
PREP = BASE/'tree14-static-crossing-foliage-preparation-v1'


def main():
    acquire(slots=2)
    assert shutil.disk_usage(ROOT).free >= 10*1024**3
    assert int(next(s.split()[1] for s in Path('/proc/meminfo').read_text().splitlines() if s.startswith('MemAvailable:')))*1024 >= 6*1024**3
    prior = json.loads((OLD/'construction.json').read_text())
    assert sha(OLD/'model.blend') == prior['model_sha256']
    packet = json.loads((PREP/'preparation.json').read_text())
    assert packet['total_pixels'] == 676
    OUT.mkdir(exist_ok=False)
    for name in ('source-packet.json','wood-role.png','neighbor-wood-context.png','views.json'):
        shutil.copy2(OLD/name,OUT/name)
    leaf = np.asarray(Image.open(OLD/'crown-static-role.png').convert('L')) > 0
    crossing = np.asarray(Image.open(OLD/'neighbor-foreground-context.png').convert('L')) > 0
    assert not np.any(leaf & crossing)
    Image.fromarray((leaf|crossing).astype(np.uint8)*255).save(OUT/'crown-static-role.png')
    Image.fromarray(np.zeros_like(crossing,np.uint8)).save(OUT/'neighbor-foreground-context.png')
    bpy.ops.wm.open_mainfile(filepath=str(OLD/'model.blend'))
    bpy.context.window.scene = bpy.data.scenes['Croisement01 Refinement']
    scene = bpy.context.scene
    bpy.context.preferences.filepaths.save_version = 0
    wood = next(o for o in scene.objects if o.get('source_node') == 'scenery-tree14-wood')
    wood_sha = geometry_hash(wood)
    tree = BVHTree.FromPolygons([wood.matrix_world@v.co for v in wood.data.vertices],[list(f.vertices) for f in wood.data.polygons])
    sine,cosine = math.sin(math.radians(35)),math.cos(math.radians(35))
    ray = Vector((0,-cosine,sine))

    def plane(x,y,depth):
        return Vector((x,-y*sine,-y*cosine))+ray*depth

    new = []
    inferred_attachments = []
    evidence = {'source_rgb_sha256':packet['source_sha256'],'native_alpha_sha256':sha(OUT/'crown-static-role.png')}
    for record in packet['clusters']:
        source = ROOT/record['image'] if not Path(record['image']).is_absolute() else Path(record['image'])
        assert sha(source) == record['sha256']
        rgba = np.asarray(Image.open(source).convert('RGBA'))
        x0,y0,x1,y1 = record['bbox']
        depths = []
        for y,x in zip(*np.nonzero(rgba[:,:,3])):
            origin = plane(x0+float(x)+.5,y0+float(y)+.5,5000)
            hit,_,_,_ = tree.ray_cast(origin,-ray,10000)
            if hit is not None:
                depths.append(hit.dot(ray))
        if not depths:
            # A one-pixel border sample can miss the retained branch mesh.
            # Record the nearest source-neighborhood support explicitly rather
            # than pretending that its own source ray hit wood.
            for distance in (1,2,4,8):
                for dx,dy in ((-distance,0),(distance,0),(0,-distance),(0,distance)):
                    px,py=(x0+x1)/2+dx,(y0+y1)/2+dy
                    hit,_,_,_=tree.ray_cast(plane(px,py,5000),-ray,10000)
                    if hit is not None:
                        depths.append(hit.dot(ray))
                        inferred_attachments.append({'cluster':record['id'],'neighbor_source_ray':[px,py],'support_world':list(hit),'role':'Inferred border attachment; original source ray missed wood.'})
                if depths:break
        assert depths, ('Crossing has no qualified nearby branch support',record['id'])
        radius = max(2.,max(x1-x0,y1-y0)/2)
        front_depth = max(depths)+radius+3
        unknown = rgba.copy()
        unknown[:,:,:3] = 105
        back_path = OUT/f'crossing-{record["id"]:02}-unknown.png'
        Image.fromarray(unknown).save(back_path)
        materials = [material(f'Static crossing {record["id"]} observed',source,True,evidence),
                     material(f'Static crossing {record["id"]} inferred back',back_path,False,evidence,two_sided=True)]
        vertices,faces,uvs,slots = [],[],[],[]
        steps = 8
        for front in (True,False):
            start = len(vertices)
            for j in range(steps+1):
                v=j/steps
                for i in range(steps+1):
                    u=i/steps
                    rounded=math.sqrt(max(0.,1-((u-.5)*1.3)**2-((v-.5)*1.3)**2))
                    depth=front_depth-radius+(radius if front else -radius)*rounded
                    vertices.append(plane(x0+(x1-x0)*u,y0+(y1-y0)*v,depth))
                    uvs.append((u,1-v))
            for j in range(steps):
                for i in range(steps):
                    a=start+j*(steps+1)+i;b=a+1;c=b+steps+1;d=a+steps+1
                    tris=((a,c,b),(a,d,c)) if front else ((a,b,c),(a,c,d))
                    faces.extend(tris);slots.extend((0 if front else 1,)*2)
        mesh=bpy.data.meshes.new(f'Static crossing {record["id"]} curved volume')
        mesh.from_pydata(vertices,[],faces);mesh.update()
        for mat in materials:mesh.materials.append(mat)
        layer=mesh.uv_layers.new(name='Foliage UV')
        for poly,slot in zip(mesh.polygons,slots):
            poly.material_index=slot
            for loop in poly.loop_indices:layer.data[loop].uv=uvs[mesh.loops[loop].vertex_index]
        obj=bpy.data.objects.new(mesh.name,mesh);scene.collection.objects.link(obj)
        obj['source_node']=f'foliage-tree14-static-crossings-{record["id"]:02}'
        obj['asset_group']=wood['asset_group'];obj['part_name']='Retained static crossing foliage and inferred source borders'
        obj['ownership_status']='Source-guided material-role hypothesis; native RGBA preserved, not an animation.'
        new.append(obj)
    assert geometry_hash(wood)==wood_sha
    saved=OUT/'model.blend';bpy.ops.wm.save_as_mainfile(filepath=str(saved))
    crowns=[o for o in scene.objects if str(o.get('source_node','')).startswith('foliage-tree14-')]
    prior.update(status='PRIVATE_COMPLETE_SOURCE_RECEIVERS_REQUIRE_JOINT_AUDIT',model_sha256=sha(saved),crown_geometry_hashes={o.name:geometry_hash(o) for o in crowns},static_crossing_pixels=676,static_crossing_objects=len(new),static_crossing_preparation_sha256=sha(PREP/'preparation.json'),previous_model_sha256=sha(OLD/'model.blend'),inferred_border_attachments=inferred_attachments)
    (OUT/'construction.json').write_text(json.dumps(prior,indent=2)+'\n')
    views=json.loads((OUT/'views.json').read_text());views['object_names']=[wood.name]+[o.name for o in crowns]
    (OUT/'views.json').write_text(json.dumps(views,indent=2)+'\n')
    render(OUT/'views.json',OUT/'views',modes=('textured',),width=384)
    images=[Image.open(OUT/f'views/view-{i}-textured.png').convert('RGB') for i in range(8)]
    w,h=images[0].size;sheet=Image.new('RGB',(w*4,h*2))
    for i,image in enumerate(images):sheet.paste(image,((i%4)*w,(i//4)*h))
    sheet.save(OUT/'material-eight.png')
    print('Saved complete static receivers',sha(saved),flush=True)


if __name__ == '__main__':
    main()
