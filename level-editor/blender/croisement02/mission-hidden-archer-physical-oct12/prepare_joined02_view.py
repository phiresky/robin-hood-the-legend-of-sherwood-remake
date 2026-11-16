"""Cull only off-camera nodes; retain exact source buffers and visible materials."""
import json,math,mmap,os,struct,sys
from pathlib import Path
import numpy as np
import qualify as q
from resource_guard import check
DEST=q.OUT/'joined02-camera-input-v2'

def main():
    assert not DEST.exists();check(q.ROOT,DEST);DEST.mkdir()
    qualification=json.loads((q.OUT/'qualification.json').read_text());row=qualification['rows'][1]
    crop=[row['source_union_box'][0]-35,-35,row['source_union_box'][2]+35,row['source_union_box'][3]+35]
    sine,cosine=math.sin(math.radians(35)),math.cos(math.radians(35));records=[]
    for candidate in row['bounds_candidates']:
        check(q.ROOT,DEST);source=q.LIB/candidate['model'];assert q.pin(source)['sha256']==candidate['model_sha256']
        with source.open('rb') as stream, mmap.mmap(stream.fileno(),0,access=mmap.ACCESS_READ) as raw:
            size=struct.unpack_from('<I',raw,12)[0];doc=json.loads(raw[20:20+size]);offset=28+size;external={};nodes=[]
            def array(i):
                a=doc['accessors'][i];bv=doc['bufferViews'][a['bufferView']];bi=bv.get('buffer',0);assert a['componentType']==5126 and a['type']=='VEC3' and 'sparse'not in a
                if bi not in external and 'uri'in doc['buffers'][bi]:external[bi]=(source.parent/doc['buffers'][bi]['uri']).read_bytes()
                return np.ndarray((a['count'],3),dtype='<f4',buffer=external.get(bi,raw),offset=(0 if bi in external else offset)+bv.get('byteOffset',0)+a.get('byteOffset',0),strides=(bv.get('byteStride',12),4)).copy()
            hidden={name for name,part in candidate['placement'].get('parts',{}).items()if part.get('hidden')}
            t=candidate['placement']['transform'];world=np.eye(4);world[:3,3]=[t['dx'],t['dz'],t['dy']/sine]
            def walk(index,parent,inherited_hidden=False):
                node=doc['nodes'][index];matrix=parent@q.matrix(node);hide=inherited_hidden or node.get('name')in hidden or bool(node.get('extras',{}).get('gameplay_only'))
                if 'mesh'in node:
                    points=[]
                    for primitive in doc['meshes'][node['mesh']]['primitives']:
                        vertices=array(primitive['attributes']['POSITION']);vertices=(np.c_[vertices,np.ones(len(vertices))]@matrix.T)[:,:3]
                        points.append(np.c_[vertices[:,0],sine*vertices[:,2]-cosine*vertices[:,1]])
                    uv=np.concatenate(points);bounds=[*uv.min(0),*uv.max(0)]
                    keep=bool(not hide and bounds[0]<=crop[2] and bounds[2]>=crop[0] and bounds[1]<=crop[3] and bounds[3]>=crop[1])
                    nodes.append({'index':index,'name':node.get('name'),'projected_bounds':bounds,'keep':keep,'hidden':hide})
                    if not keep:del node['mesh']
                for child in node.get('children',[]):walk(child,matrix,hide)
            for node in doc['scenes'][doc.get('scene',0)]['nodes']:walk(node,world)
            # A glTF buffer may reference the complete GLB as opaque bytes when all
            # embedded buffer-view offsets include its binary chunk prefix.
            for bi,buffer in enumerate(doc['buffers']):
                if 'uri'in buffer:buffer['uri']=os.path.relpath((source.parent/buffer['uri']).resolve(),DEST)
                else:
                    buffer['uri']=os.path.relpath(source,DEST);buffer['byteLength']=len(raw)
                    for view in doc['bufferViews']:
                        if view.get('buffer',0)==bi:view['byteOffset']=view.get('byteOffset',0)+offset
            for image in doc.get('images',[]):
                if 'uri'in image:image['uri']=os.path.relpath((source.parent/image['uri']).resolve(),DEST)
            target=DEST/(candidate['id']+'.gltf');target.write_text(json.dumps(doc,separators=(',',':'))+'\n')
            records.append({'asset':candidate['id'],'source':q.pin(source),'view':q.pin(target),'kept_nodes':sum(n['keep']for n in nodes),'nodes':nodes})
    (DEST/'report.json').write_text(json.dumps({'crop':crop,'qualification':q.pin(q.OUT/'qualification.json'),'records':records,'policy':'Conservative exact transformed vertex bounds. Only wholly off-camera or explicitly hidden nodes culled; retained geometry, UV, image bytes and materials unchanged. Buffers reference immutable source files; no texture resizing.'},indent=2)+'\n')
    print([(r['asset'],r['kept_nodes'],len(r['nodes']))for r in records])

if __name__=='__main__':
    sys.path.insert(0,str(Path(__file__).resolve().parents[3]/'refinement'))
    from render_slots import acquire,release
    acquire(slots=2)
    try:main()
    finally:release()
