from pathlib import Path
import argparse,json,struct,hashlib
p=argparse.ArgumentParser();p.add_argument('--output',required=True,type=Path);args=p.parse_args();B=Path(__file__).resolve().parent.parent
raw=(B/'coherent-owner-body-v27/phase-00.glb').read_bytes();n=struct.unpack_from('<I',raw,12)[0];g=json.loads(raw[20:20+n]);blob=raw[28+n:];g.pop('animations',None)
for mesh in g['meshes']:
 mesh.pop('weights',None)
 for primitive in mesh['primitives']:primitive.pop('targets',None)
for node in g['nodes']:node.pop('weights',None)
j=json.dumps(g,separators=(',',':')).encode();j+=b' '*(-len(j)%4);output=struct.pack('<III',0x46546c67,2,28+len(j)+len(blob))+struct.pack('<II',len(j),0x4e4f534a)+j+struct.pack('<II',len(blob),0x004e4942)+blob
assert hashlib.sha256(output).hexdigest()=='1aaf98d1666c77d6ae8578c710b28631e527319e49972720b22f1a37c653cd4a'
args.output.parent.mkdir(parents=True,exist_ok=True)
with args.output.open('xb') as f:f.write(output)
print('PASS_EXACT_STATIC_PHASE_ZERO',len(output))
