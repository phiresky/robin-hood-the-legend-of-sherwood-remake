"""Export approved editable atlas on retained exact topology; reject geometry/UV drift."""
import sys,json,hashlib,struct,copy
from pathlib import Path
import bpy
import numpy as np
def geometry(o):
    me = o.data
    co = np.zeros(len(me.vertices) * 3, np.float32)
    me.vertices.foreach_get('co', co)
    lv = np.zeros(len(me.loops), np.int32)
    me.loops.foreach_get('vertex_index', lv)
    ls = np.zeros(len(me.polygons), np.int32)
    me.polygons.foreach_get('loop_start', ls)
    mi = np.zeros(len(me.polygons), np.int32)
    me.polygons.foreach_get('material_index', mi)
    sm = np.zeros(len(me.polygons), bool)
    me.polygons.foreach_get('use_smooth', sm)
    uv = {}
    for u in me.uv_layers:
        a = np.zeros(len(me.loops) * 2, np.float32)
        u.data.foreach_get('uv', a)
        uv[u.name] = hashlib.sha256(a.tobytes()).hexdigest()
    h = hashlib.sha256()
    for a in (co, lv, ls, mi, sm, np.array([x for r in o.matrix_world for x in r], np.float64)):
        h.update(a.tobytes())
    return dict(geometry_sha256=h.hexdigest(), uv_sha256=uv, vertices=len(me.vertices), faces=len(me.polygons), uv_active=me.uv_layers.active.name, uv_render=next((u.name for u in me.uv_layers if u.active_render)))
args=sys.argv[sys.argv.index('--')+1:];assert len(args)==2,'Pass retained bundle directory and new output directory';bundle=Path(args[0]);D=Path(args[1]);D.mkdir(exist_ok=False);R=bundle/'approvals/root-appearance-decision.json';approved=json.loads(R.read_text());sha=lambda p:hashlib.sha256(Path(p).read_bytes()).hexdigest();P=bundle/'master/group-052.blend';B=bundle/'master/topology-baseline.glb'
assert sha(P)==approved['master_sha256'];assert sha(B)=='85555c0fad85720bdba47b855d914afaaccb1635f46cd73b34095ba4864f40a8';bpy.ops.wm.open_mainfile(filepath=str(P));o=bpy.context.scene.objects['Candidate bank 52'];assert geometry(o)=={'geometry_sha256': '05731dc06b010016e472db52135ae7cb7a4c45b404180251cce579c7df9706dd', 'uv_sha256': {'Native seed coordinates': '9f37e6994ff24940a1dfa7979819923a2f8c0347201c5459f266a3ae73ef3aab', 'Inferred surface unwrap': 'ebc118b5e5ef5c1d79c9816ab4060dd4db30d1dc18332110d4ba4f101385eed7'}, 'vertices': 51464, 'faces': 102550, 'uv_active': 'Native seed coordinates', 'uv_render': 'Native seed coordinates'},'Editable geometry/UV drift requires new scope'
m=next(s.material for s in o.material_slots if s.material.name.startswith('Inferred bank stone fill'));tex=next(n for n in m.node_tree.nodes if n.type=='TEX_IMAGE');assert tex.image.packed_file;png=bytes(tex.image.packed_file.data);assert hashlib.sha256(png).hexdigest()==sha(bundle/'master/inferred-stone.png');(D/'inferred-from-master.png').write_bytes(png)
raw=B.read_bytes();n=struct.unpack_from('<I',raw,12)[0];doc=json.loads(raw[20:20+n]);old=copy.deepcopy(doc);bl=struct.unpack_from('<I',raw,20+n)[0];binary=raw[28+n:28+n+bl];assert len(doc['buffers'])==1 and 'uri' not in doc['buffers'][0];mi=next(i for i,m in enumerate(doc['materials']) if m.get('name','').startswith('Inferred bank'));ti=doc['materials'][mi]['pbrMetallicRoughness']['baseColorTexture']['index'];ii=doc['textures'][ti]['source'];off=(len(binary)+3)//4*4;newbin=binary+b'\0'*(off-len(binary))+png;newbin+=b'\0'*(-len(newbin)%4);bv=len(doc['bufferViews']);doc['bufferViews'].append({'buffer':0,'byteOffset':off,'byteLength':len(png)});doc['images'][ii]['bufferView']=bv;doc['buffers'][0]['byteLength']=len(newbin)
for key in ['meshes','accessors','nodes','scenes','materials','textures','samplers']:assert doc[key]==old[key]
assert newbin[:len(binary)]==binary;j=json.dumps(doc,separators=(',',':')).encode();j+=b' '*(-len(j)%4);(D/'model.glb').write_bytes(struct.pack('<4sII',b'glTF',2,28+len(j)+len(newbin))+struct.pack('<II',len(j),0x4e4f534a)+j+struct.pack('<II',len(newbin),0x004e4942)+newbin);assert sha(D/'model.glb')==approved['model_sha256'];assert sha(P)==approved['master_sha256'];report={'status':'EXACT_EDITABLE_REEXPORT_PASS','model_sha256':sha(D/'model.glb'),'master_sha256':sha(P),'baseline_topology_sha256':sha(B),'packed_image_sha256':hashlib.sha256(png).hexdigest(),'geometry_uv_guard_pass':True,'original_binary_prefix_identical':True,'approval_receipt_sha256':sha(R),'recipe_sha256':sha(Path(__file__)),'retention_requirement':'Retain baseline topology GLB together with editable master and this recipe. Geometry changes require explicit new geometry export/approval; texture edits extract packed image only.'};(D/'report.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps(report))
