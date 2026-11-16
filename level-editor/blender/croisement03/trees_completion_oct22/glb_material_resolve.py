"""Materials equal after resolving every textureInfo.index to its (sampler, image) pair.
python3 -I glb_material_resolve.py <a.glb> <b.glb>"""
import json, struct, sys
def doc(p):
    raw = open(p, 'rb').read(); n = struct.unpack_from('<I', raw, 12)[0]; return json.loads(raw[20:20 + n])
def resolve(d):
    def fix(o):
        if isinstance(o, dict):
            o = {k: fix(v) for k, v in o.items()}
            if 'index' in o and isinstance(o['index'], int) and ('texCoord' in o or len(o) <= 3):
                t = d['textures'][o['index']]; o['index'] = {'sampler': d['samplers'][t['sampler']], 'image': t['source']}
            return o
        if isinstance(o, list): return [fix(v) for v in o]
        return o
    return fix(d['materials'])
a, b = doc(sys.argv[1]), doc(sys.argv[2])
print(json.dumps({'materials_equal_after_texture_resolution': resolve(a) == resolve(b), 'textures': [len(a['textures']), len(b['textures'])]}))
